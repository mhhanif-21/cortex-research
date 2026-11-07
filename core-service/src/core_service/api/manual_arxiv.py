"""Router pembuatan laporan manual arXiv yang memakai satu dependency scope tenant aktif."""

from persistence.format_studio import StudioNotFoundError, StudioConflictError
from fastapi import APIRouter, Depends, Header
from contracts.api.v1.manual_arxiv import (
    ManualArxivPreviewRequest,
    ManualArxivPreviewResponse,
    ManualArxivRequest,
)
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from core_service.api.dependencies import get_request_context, require_active_tenant
from core_service.infrastructure.manual_arxiv_runtime import ArxivNotFoundError, ManualArxivError, ManualArxivService, WithdrawnConfirmationRequired
from core_service.middleware.errors import ApplicationError
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding

router = APIRouter(prefix="/v1/papers", tags=["papers"])
_service: ManualArxivService | None = None


def set_manual_arxiv_service(service: ManualArxivService | None) -> None:
    """Menetapkan layanan manual arXiv saat komposisi runtime atau pengujian."""

    global _service
    if set_runtime_binding("manual_arxiv_service", service):
        return
    _service = service


def get_manual_arxiv_service() -> ManualArxivService:
    """Mengembalikan layanan manual arXiv dan gagal tertutup bila belum dikonfigurasi."""

    service = get_runtime_binding("manual_arxiv_service", _service)
    if service is None:
        raise ApplicationError(code=ErrorCode.UNAVAILABLE, message="Manual Arxiv generation is not configured", status_code=503)
    return service


@router.post("/preview", response_model=ManualArxivPreviewResponse)
async def preview_manual_arxiv(
    command: ManualArxivPreviewRequest,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Menghasilkan pratinjau metadata arXiv hanya untuk tenant aktif pemanggil."""

    try:
        return await get_manual_arxiv_service().preview(
            tenant_id=scope.tenant_id,
            user_id=ctx.principal.user_id,
            arxiv_input=command.arxiv_input,
            pipeline_version=command.pipeline_version,
            **({"format_id": command.format_id, "format_revision": command.format_revision} if command.format_id else {}),
        )
    except StudioNotFoundError as error:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message="Paper or format not found", status_code=404) from error
    except StudioConflictError as error:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(error), status_code=409) from error
    except ArxivNotFoundError as exc:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message=str(exc), status_code=404) from exc
    except ManualArxivError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc


@router.post("/manual", status_code=202)
async def submit_manual_arxiv(
    command: ManualArxivRequest,
    x_idempotency_key: str = Header(..., alias="X-Idempotency-Key", min_length=16, max_length=128),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Menyerahkan permintaan laporan manual arXiv ke antrean tenant aktif."""

    try:
        return await get_manual_arxiv_service().submit(
            tenant_id=scope.tenant_id,
            user_id=ctx.principal.user_id,
            arxiv_input=command.arxiv_input,
            idempotency_key=x_idempotency_key.strip(),
            withdrawn_confirmation=command.withdrawn_confirmation,
            pipeline_version=command.pipeline_version,
            **({"format_id": command.format_id, "format_revision": command.format_revision} if command.format_id else {}),
            correlation_id=ctx.correlation_id,
        )
    except StudioNotFoundError as error:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message="Paper or format not found", status_code=404) from error
    except StudioConflictError as error:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(error), status_code=409) from error
    except WithdrawnConfirmationRequired as exc:
        raise ApplicationError(code=ErrorCode.WITHDRAWN_CONFIRMATION_REQUIRED, message=str(exc), status_code=409) from exc
    except ArxivNotFoundError as exc:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message=str(exc), status_code=404) from exc
    except ManualArxivError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc
