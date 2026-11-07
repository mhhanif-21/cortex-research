"""Custom paper search router — on-demand arXiv discovery by category."""
from persistence.format_studio import StudioNotFoundError, StudioConflictError
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header

from contracts.api.v1.custom_search import (
    CustomSearchGenerateRequest,
    CustomSearchGenerateResponse,
    CustomSearchRequest,
    CustomSearchResponse,
)
from contracts.auth import TenantScope
from contracts.errors import ErrorCode
from core_service.api.dependencies import get_request_context, require_active_tenant, RequestContext
from core_service.middleware.errors import ApplicationError
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding
from ..infrastructure.custom_search_runtime import (
    CustomSearchService,
    CustomSearchError,
    CustomSearchQuotaError,
    InvalidCategoryError,
)

router = APIRouter(prefix="/v1/custom-search", tags=["custom_search"])
_service: CustomSearchService | None = None


def get_custom_search_service() -> CustomSearchService:
    """Mengambil layanan pencarian kustom, gagal bila belum dikonfigurasi."""
    service = get_runtime_binding("custom_search_service", _service)
    if service is None:
        raise ApplicationError(
            code=ErrorCode.UNAVAILABLE,
            message="Custom search is not configured",
            status_code=503,
        )
    return service


def set_custom_search_service(service: CustomSearchService | None) -> None:
    """Menetapkan layanan pencarian kustom yang aktif."""
    global _service
    if set_runtime_binding("custom_search_service", service):
        return
    _service = service


@router.post("", response_model=CustomSearchResponse)
async def perform_custom_search(
    request: CustomSearchRequest,
    context: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Menjalankan pencarian kustom berdasarkan permintaan klien."""
    service = get_custom_search_service()
    try:
        return await service.search(
            tenant_id=scope.tenant_id,
            user_id=context.principal.user_id,
            category_key=request.category_key,
            max_results=request.max_results,
        )
    except StudioNotFoundError as error:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message="Paper or format not found", status_code=404) from error
    except StudioConflictError as error:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(error), status_code=409) from error
    except InvalidCategoryError as exc:
        raise ApplicationError(code=ErrorCode.BAD_REQUEST, message=str(exc), status_code=400) from exc
    except CustomSearchError as exc:
        raise ApplicationError(code=ErrorCode.INTERNAL_ERROR, message=str(exc), status_code=500) from exc


@router.post("/{session_id}/generate", response_model=CustomSearchGenerateResponse)
async def generate_from_custom_search(
    session_id: UUID,
    request: CustomSearchGenerateRequest,
    context: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
    x_idempotency_key: str | None = Header(None, alias="X-Idempotency-Key"),
):
    """Membuat laporan dari hasil pencarian kustom untuk sesi tertentu."""
    service = get_custom_search_service()
    idempotency_key = x_idempotency_key.strip() if x_idempotency_key else str(uuid4())
    try:
        return await service.generate(
            tenant_id=scope.tenant_id,
            user_id=context.principal.user_id,
            session_id=session_id,
            selected_candidate_ids=request.selected_candidate_ids,
            pipeline_version=request.pipeline_version,
            **({"format_id": request.format_id, "format_revision": request.format_revision} if request.format_id else {}),
            correlation_id=context.correlation_id,
            idempotency_key=idempotency_key,
        )
    except StudioNotFoundError as error:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message="Paper or format not found", status_code=404) from error
    except StudioConflictError as error:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(error), status_code=409) from error
    except CustomSearchQuotaError as exc:
        raise ApplicationError(code=ErrorCode.QUOTA_EXHAUSTED, message=str(exc), status_code=429) from exc
    except CustomSearchError as exc:
        raise ApplicationError(code=ErrorCode.BAD_REQUEST, message=str(exc), status_code=400) from exc
