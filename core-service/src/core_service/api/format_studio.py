"""API Studio terautentikasi yang hanya mengantrekan kerja model pada worker."""

from uuid import UUID, uuid5, NAMESPACE_URL

from fastapi import APIRouter, Depends, HTTPException, Query

from contracts.api.v1.format_studio import (
    CreateStudioRoom, StudioCommandRequest, StudioMessageRequest, StudioExampleRequest, StudioPublishRequest, StudioNameRequest,
)
from contracts.api.v1.format_studio_responses import StudioRoomResponse, StudioCommandResponse
from contracts.api.v1.custom_search import CustomSearchRequest, CustomSearchResponse
from contracts.arxiv import parse_arxiv_reference
from contracts.auth import TenantScope
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context, require_active_tenant
from core_service.infrastructure.runtime_bindings import get_runtime_binding, legacy_runtime_bindings
from persistence.format_studio import StudioRepository, StudioNotFoundError, StudioConflictError

router = APIRouter(prefix="/v1/format-studio", tags=["format-studio"])


async def get_repository(ctx: RequestContext = Depends(get_request_context),
                         scope: TenantScope = Depends(require_active_tenant)):
    """Mengikat repository pada autentikasi existing dan menerjemahkan konflik domain."""
    try:
        yield scoped_repository(ctx, scope)
    except StudioNotFoundError as error:
        raise HTTPException(404, "Resource not found") from error
    except StudioConflictError as error:
        raise HTTPException(409, str(error)) from error


def scoped_repository(ctx: RequestContext, scope: TenantScope) -> StudioRepository:
    """Menyediakan repository untuk jalur custom tanpa memaksakan DB pada adapter builtin lokal."""
    pool = get_runtime_binding("database_pool", legacy_runtime_bindings().get("database_pool"))
    if pool is None:
        raise HTTPException(503, "Studio storage is unavailable")
    return StudioRepository(pool, scope.tenant_id, ctx.principal.user_id)


def public_room(room: dict, *, include_documents: bool = True, active_command=None) -> dict:
    """Memisahkan konten percakapan dari sumber mentah, ledger dan checkpoint internal."""
    runs = [{key: run.get(key) for key in (
        "id", "paper_id", "spec_version", "status", "failure", "quality_findings", "document",
    )} for run in room["runs"].values()]
    if not include_documents:
        for run in runs:
            run.pop("document", None)
    messages = [dict(message, id=message.get("id") or str(uuid5(NAMESPACE_URL, f"studio:{room['id']}:message:{index}")))
                for index, message in enumerate(room["messages"])]
    # Snapshot penuh hanya dikirim pada artefak terbaru agar payload polling tidak tumbuh tiap revisi;
    # artefak lama tetap membawa spec_version dan updated_sections untuk label riwayat.
    for message in [item for item in messages if item.get("specification_snapshot")][:-1]:
        message.pop("specification_snapshot")
    sources = room.get("sources", {})
    paused = room["state"] in {"paused_quota", "paused_provider"}
    batch = room.get("preview_run_ids") or [run["id"] for run in runs if run["spec_version"] == room["spec_version"]]
    ready = bool(batch and room["examples"] and not room.get("previews_invalidated") and not room.get("preview_queue")
                 and all(room["runs"][identifier]["status"] == "ready" for identifier in batch))
    return {key: room.get(key) for key in (
        "id", "version", "spec_version", "name", "state", "active_run", "examples", "specification", "summary", "published",
    )} | {"runs": runs, "messages": messages, "preview_run_ids": room.get("preview_run_ids", []),
          "example_details": [{"reference": reference, "title": sources.get(reference, {}).get("title")}
                              for reference in room["examples"]],
          "active_command": public_command(active_command) if active_command else None,
          "capabilities": {"can_summarize": ready and active_command is None, "can_continue": paused and active_command is None,
                           "can_message": active_command is None and not room.get("pending_chat", False),
                           "can_attach": active_command is None and len(room["examples"]) < 3}}


def public_command(command: dict) -> dict:
    """Menyajikan hasil polling tanpa mengekspor input atau traceback worker."""
    return {key: command.get(key) for key in ("id", "room_id", "kind", "status", "result", "failure_code", "created_at", "updated_at")}


@router.post("/rooms", status_code=201, response_model=StudioRoomResponse, response_model_exclude_unset=True)
async def create_room(body: CreateStudioRoom, repo=Depends(get_repository)) -> dict:
    """Membuat room kosong yang tersimpan sebelum model dihubungi."""
    created = await repo.create(body.request_id)
    await repo.ensure_worker_warm()
    return public_room(created)


@router.get("/rooms")
async def list_rooms(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
                     repo=Depends(get_repository)) -> dict:
    """Menyajikan daftar draft dan format percakapan milik pengguna aktif."""
    await repo.ensure_worker_warm()
    return {"items": await repo.rooms(limit=limit, offset=offset)}


@router.get("/rooms/{room_id}", response_model=StudioRoomResponse, response_model_exclude_unset=True)
async def read_room(room_id: UUID, include_documents: bool = True, repo=Depends(get_repository)) -> dict:
    """Membaca ulang kemajuan durable setelah aplikasi ditutup atau worker berganti."""
    room, command = await repo.client_snapshot(room_id)
    if command is None:
        await repo.ensure_worker_warm()
    return public_room(room, include_documents=include_documents, active_command=command)


@router.get("/rooms/{room_id}/previews/{run_id}")
async def read_preview(room_id: UUID, run_id: UUID, repo=Depends(get_repository)) -> dict:
    """Membaca satu dokumen preview milik room yang telah selesai diproses."""
    room = await repo.room(room_id)
    run = room["runs"].get(str(run_id))
    if run is None:
        raise HTTPException(404, "Preview not found")
    if run.get("status") != "ready" or run.get("document") is None:
        raise HTTPException(409, "Preview is not ready")
    return {"id": str(run_id), "document": run["document"]}


@router.get("/commands/{command_id}", response_model=StudioCommandResponse)
async def read_command(command_id: UUID, repo=Depends(get_repository)) -> dict:
    """Memeriksa state command yang sebelumnya diterima dengan HTTP 202."""
    return public_command(await repo.command(command_id))


@router.post("/rooms/{room_id}/example-search", response_model=CustomSearchResponse)
async def search_examples(room_id: UUID, body: CustomSearchRequest, repo=Depends(get_repository)):
    """Memakai discovery Explore dengan sesi khusus contoh dan pengecekan pemilik room."""
    from core_service.api.custom_search import get_custom_search_service
    from core_service.infrastructure.custom_search_errors import CustomSearchError, InvalidCategoryError

    await repo.room(room_id)
    await repo.ensure_worker_warm()
    try:
        return await get_custom_search_service().search(
            tenant_id=str(repo.tenant), user_id=str(repo.user), category_key=body.category_key,
            max_results=body.max_results, studio_room_id=room_id,
        )
    except InvalidCategoryError as error:
        raise HTTPException(422, str(error)) from error
    except CustomSearchError as error:
        raise HTTPException(503, "Paper search is temporarily unavailable") from error


async def enqueue(repo, room_id, kind, body, payload, ctx):
    """Memakai satu kebijakan idempotency dan optimistic version untuk seluruh command."""
    command = await repo.enqueue(room_id, kind, payload, request_id=body.request_id,
                                 expected_version=body.expected_version, correlation_id=ctx.correlation_id)
    return public_command(command)


@router.post("/rooms/{room_id}/examples", status_code=202, response_model=StudioCommandResponse)
async def attach_example(room_id: UUID, body: StudioExampleRequest, repo=Depends(get_repository),
                         ctx: RequestContext = Depends(get_request_context)) -> dict:
    """Mengantrekan acquisition arXiv yang sama untuk pilihan Explore maupun ID/link."""
    try:
        parse_arxiv_reference(body.reference)
    except ValueError as error:
        raise HTTPException(422, "Use an arXiv ID or link") from error
    return await enqueue(repo, room_id, "attach", body, {"reference": body.reference}, ctx)


@router.post("/rooms/{room_id}/messages", status_code=202, response_model=StudioCommandResponse)
async def send_message(room_id: UUID, body: StudioMessageRequest, repo=Depends(get_repository),
                       ctx: RequestContext = Depends(get_request_context)) -> dict:
    """Menerima pesan dan langsung mengembalikan identitas command untuk polling."""
    return await enqueue(repo, room_id, "chat", body, {"text": body.text}, ctx)


@router.delete("/rooms/{room_id}/examples/{reference}", response_model=StudioRoomResponse,
               response_model_exclude_unset=True)
async def remove_example(room_id: UUID, reference: str, expected_version: int = Query(ge=1),
                         repo=Depends(get_repository)) -> dict:
    """Menghapus contoh aktif dengan pemeriksaan versi dan mempertahankan riwayat preview."""
    try:
        parsed = parse_arxiv_reference(reference)
        canonical = parsed.identifier + (parsed.revision or "")
    except ValueError as error:
        raise HTTPException(422, "Use a pinned arXiv reference") from error
    if not parsed.revision:
        raise HTTPException(422, "Use a pinned arXiv reference")
    return public_room(await repo.remove_example(room_id, canonical, expected_version), include_documents=False)


@router.post("/rooms/{room_id}/continue", status_code=202, response_model=StudioCommandResponse)
async def continue_room(room_id: UUID, body: StudioCommandRequest, repo=Depends(get_repository),
                        ctx: RequestContext = Depends(get_request_context)) -> dict:
    """Mengantrekan pemulihan checkpoint Studio tanpa mengulang tahap lengkap."""
    return await enqueue(repo, room_id, "continue", body, {}, ctx)


@router.post("/rooms/{room_id}/summary", status_code=202, response_model=StudioCommandResponse)
async def summarize_room(room_id: UUID, body: StudioCommandRequest, repo=Depends(get_repository),
                         ctx: RequestContext = Depends(get_request_context)) -> dict:
    """Meminta ringkasan aturan final tanpa menerbitkan format secara implisit."""
    return await enqueue(repo, room_id, "summarize", body, {}, ctx)


@router.post("/rooms/{room_id}/publish", status_code=202, response_model=StudioCommandResponse)
async def publish_room(room_id: UUID, body: StudioPublishRequest, repo=Depends(get_repository),
                       ctx: RequestContext = Depends(get_request_context)) -> dict:
    """Mengikat persetujuan akhir ke hash yang tepat sebelum revisi diterbitkan."""
    return await enqueue(repo, room_id, "publish", body,
                         {"specification_hash": body.specification_hash, "summary_hash": body.summary_hash}, ctx)


@router.put("/rooms/{room_id}/name", response_model=StudioRoomResponse, response_model_exclude_unset=True)
async def rename_studio_room(room_id: UUID, body: StudioNameRequest, repo=Depends(get_repository)) -> dict:
    """Menyimpan nama tanpa model dan mempertahankan checkpoint isi yang sama."""
    from persistence.studio_metadata import rename_room

    return public_room(await rename_room(repo, room_id, body.name, body.expected_version), include_documents=False)
