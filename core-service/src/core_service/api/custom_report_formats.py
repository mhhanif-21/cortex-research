"""Katalog format dinamis dan pembacaan dokumen generik untuk seluruh format laporan."""

from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse

from contracts.report_document import ReportDocument
from contracts.report_document_markdown import document_from_markdown
from contracts.report_formats import REPORT_FORMAT_LABELS
from contracts.api.v1.format_studio import CustomReportRequest
from contracts.api.v1.report_pipeline import ReportGenerationSubmission
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.api.format_studio import get_repository
from core_service.infrastructure.runtime_bindings import get_runtime_binding, legacy_runtime_bindings
from persistence.format_studio import decode
from core_service.api.custom_report_submission import submit_custom_report

router = APIRouter(tags=["report-formats"])


@router.post("/v1/custom-reports", status_code=202)
async def generate_custom_report(body: CustomReportRequest, repo=Depends(get_repository),
                                 ctx: RequestContext = Depends(get_request_context)) -> ReportGenerationSubmission:
    """Memulai laporan biasa dari revisi immutable yang sudah disetujui pengguna."""
    return await submit_custom_report(repo, body, ctx.correlation_id)


@router.get("/v1/report-formats")
async def list_formats(repo=Depends(get_repository)) -> dict:
    """Menggabungkan format bawaan kompatibel dan revisi custom yang sudah disimpan."""
    builtin = [{"format_key": key, "name": label, "kind": "builtin", "pipeline_version": key, "revision": 1}
               for key, label in REPORT_FORMAT_LABELS.items()]
    custom = [dict(row, format_key=str(row["format_id"]), kind="custom", pipeline_version="custom_format_v1")
              for row in await repo.formats()]
    return {"items": builtin + custom}


@router.get("/v1/report-formats/{format_id}/revisions/{revision}")
async def read_format_revision(format_id: UUID, revision: int, repo=Depends(get_repository)) -> dict:
    """Membaca aturan isi versi tertentu tanpa mengekspor state percakapan internal."""
    row = await repo.revision(format_id, revision, include_archived=True)
    return {key: row[key] for key in ("format_id", "revision", "name", "specification", "specification_hash")}


@router.delete("/v1/report-formats/{format_id}", status_code=204)
async def archive_format(format_id: UUID, repo=Depends(get_repository)) -> None:
    """Menghapus format dari katalog aktif sambil menjaga laporan lama tetap terbaca."""
    await repo.archive(format_id)


@router.get("/v1/reports/{report_id}/document", response_model=ReportDocument)
async def read_report_document(report_id: UUID, repo=Depends(get_repository)) -> ReportDocument:
    """Menyajikan skema identik untuk laporan bawaan lama, baru dan custom."""
    row = await repo.pool.fetchrow(
        """SELECT r.*,a.format_payload,a.source_hash,p.title,p.arxiv_id,p.source_revision FROM reports r
           JOIN report_pipeline_artifacts a ON a.report_id=r.id AND a.tenant_id=r.tenant_id AND a.user_id=r.user_id
           JOIN papers p ON p.id=r.paper_id AND p.tenant_id=r.tenant_id AND p.user_id=r.user_id
           WHERE r.id=$1 AND r.tenant_id=$2 AND r.user_id=$3 AND r.deleted_at IS NULL AND r.status='report_ready'""",
        report_id, repo.tenant, repo.user,
    )
    if row is None:
        raise HTTPException(404, "Report not found")
    payload = decode(row["format_payload"]) or {}
    if payload.get("document"):
        return ReportDocument.model_validate(payload["document"])
    revision = str(row["source_revision"])
    revision = revision if revision.startswith("v") else "v" + revision
    source_identifier = row["arxiv_id"]
    if not source_identifier.endswith(revision):
        source_identifier += revision
    return document_from_markdown(row["content_markdown"], title=row["title"],
        format_key=str(row["format_id"] or row["pipeline_version"]), revision=row["format_revision"] or 1,
        source_identifier=source_identifier, source_hash=row["source_hash"])


@router.get("/v1/format-studio/rooms/{room_id}/assets/{asset_id}", status_code=307)
async def read_preview_asset(room_id: UUID, asset_id: UUID, repo=Depends(get_repository)):
    """Mengotorisasi gambar contoh dari manifest sumber sebelum menandatangani URL singkat."""
    room = await repo.room(room_id)
    asset = next((visual for source in room.get("sources", {}).values() for visual in source["visuals"]
                  if visual.get("asset_id") == str(asset_id) and visual["available"]), None)
    prefix = f"tenants/{repo.tenant}/users/{repo.user}/reports/{room_id}/assets/"
    if asset is None or not asset.get("object_key", "").startswith(prefix):
        raise HTTPException(404, "Asset not found")
    gateway = get_runtime_binding("private_asset_gateway", legacy_runtime_bindings().get("private_asset_gateway"))
    if gateway is None:
        raise HTTPException(503, "Private asset storage is unavailable")
    url = await gateway.signed_read_url(asset["object_key"])
    return RedirectResponse(url, status_code=307, headers={"Cache-Control": "private,no-store"})
