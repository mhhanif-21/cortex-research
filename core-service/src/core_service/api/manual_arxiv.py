from fastapi import APIRouter, Depends, Header
from contracts.api.v1.manual_arxiv import (
    ManualArxivPreviewRequest,
    ManualArxivPreviewResponse,
    ManualArxivRequest,
)
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.api.reports import get_tenant_id
from core_service.infrastructure.manual_arxiv_runtime import ArxivNotFoundError, ManualArxivError, ManualArxivService, WithdrawnConfirmationRequired
from core_service.middleware.errors import ApplicationError

router = APIRouter(prefix="/v1/papers", tags=["papers"])
_service: ManualArxivService | None = None
def set_manual_arxiv_service(service: ManualArxivService | None) -> None:
    global _service; _service = service
def get_manual_arxiv_service() -> ManualArxivService:
    if _service is None: raise ApplicationError(code="unavailable",message="Manual Arxiv generation is not configured",status_code=503)
    return _service

@router.post("/preview", response_model=ManualArxivPreviewResponse)
async def preview_manual_arxiv(
    command: ManualArxivPreviewRequest,
    ctx: RequestContext = Depends(get_request_context),
):
    try:
        tenant_id = get_tenant_id(ctx)
        return await get_manual_arxiv_service().preview(
            tenant_id=tenant_id,
            user_id=ctx.principal.user_id,
            arxiv_input=command.arxiv_input,
            pipeline_version=command.pipeline_version,
        )
    except ArxivNotFoundError as exc: raise ApplicationError(code="not_found",message=str(exc),status_code=404) from exc
    except ManualArxivError as exc: raise ApplicationError(code="validation_error",message=str(exc),status_code=422) from exc

@router.post("/manual", status_code=202)
async def submit_manual_arxiv(
    command: ManualArxivRequest,
    x_idempotency_key: str = Header(..., alias="X-Idempotency-Key", min_length=16, max_length=128),
    ctx: RequestContext = Depends(get_request_context),
):
    try:
        tenant_id = get_tenant_id(ctx)
        return await get_manual_arxiv_service().submit(
            tenant_id=tenant_id,
            user_id=ctx.principal.user_id,
            arxiv_input=command.arxiv_input,
            idempotency_key=x_idempotency_key.strip(),
            withdrawn_confirmation=command.withdrawn_confirmation,
            pipeline_version=command.pipeline_version,
            correlation_id=ctx.correlation_id,
        )
    except WithdrawnConfirmationRequired as exc: raise ApplicationError(code="withdrawn_confirmation_required",message=str(exc),status_code=409) from exc
    except ArxivNotFoundError as exc: raise ApplicationError(code="not_found",message=str(exc),status_code=404) from exc
    except ManualArxivError as exc: raise ApplicationError(code="validation_error",message=str(exc),status_code=422) from exc
