"""Custom paper search router — on-demand arXiv discovery by category."""
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header

from contracts.api.v1.custom_search import (
    CustomSearchGenerateRequest,
    CustomSearchGenerateResponse,
    CustomSearchRequest,
    CustomSearchResponse,
)
from core_service.api.dependencies import get_request_context, RequestContext
from core_service.api.reports import get_tenant_id
from core_service.middleware.errors import ApplicationError
from ..infrastructure.custom_search_runtime import (
    CustomSearchService,
    CustomSearchError,
    InvalidCategoryError,
)

router = APIRouter(prefix="/v1/custom-search", tags=["custom_search"])
_service: CustomSearchService | None = None


def get_custom_search_service() -> CustomSearchService:
    if _service is None:
        raise ApplicationError(
            code="unavailable",
            message="Custom search is not configured",
            status_code=503,
        )
    return _service


def set_custom_search_service(service: CustomSearchService | None) -> None:
    global _service
    _service = service


@router.post("", response_model=CustomSearchResponse)
async def perform_custom_search(
    request: CustomSearchRequest,
    context: RequestContext = Depends(get_request_context),
):
    service = get_custom_search_service()
    try:
        tenant_id = get_tenant_id(context)
        return await service.search(
            tenant_id=tenant_id,
            user_id=context.principal.user_id,
            category_key=request.category_key,
            max_results=request.max_results,
        )
    except InvalidCategoryError as exc:
        raise ApplicationError(code="validation", message=str(exc), status_code=400) from exc
    except CustomSearchError as exc:
        raise ApplicationError(code="internal", message=str(exc), status_code=500) from exc


@router.post("/{session_id}/generate", response_model=CustomSearchGenerateResponse)
async def generate_from_custom_search(
    session_id: UUID,
    request: CustomSearchGenerateRequest,
    context: RequestContext = Depends(get_request_context),
    x_idempotency_key: str | None = Header(None, alias="X-Idempotency-Key"),
):
    service = get_custom_search_service()
    idempotency_key = x_idempotency_key.strip() if x_idempotency_key else str(uuid4())
    try:
        tenant_id = get_tenant_id(context)
        return await service.generate(
            tenant_id=tenant_id,
            user_id=context.principal.user_id,
            session_id=session_id,
            selected_candidate_ids=request.selected_candidate_ids,
            pipeline_version=request.pipeline_version,
            correlation_id=context.correlation_id,
            idempotency_key=idempotency_key,
        )
    except CustomSearchError as exc:
        raise ApplicationError(code="validation", message=str(exc), status_code=400) from exc
