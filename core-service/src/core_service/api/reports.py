from fastapi import APIRouter, Depends, Header, Path, Query
from typing import Optional
from uuid import UUID
from contracts.api.v1.report_pipeline import (
    ReportArtifactRead,
    ReportGenerateRequest,
    ReportGenerationSubmission,
    ReportPage,
    ReportPipelineStatus,
)
from contracts.auth import MembershipStatus
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.middleware.errors import ApplicationError
from core_service.domain.library_service import LibraryService
from core_service.domain.library import MockReportLibraryRepository
from core_service.domain.report_pipeline_repository import (
    InvalidReportCursorError,
    ReportPipelineConflictError,
    ReportPipelineNotFoundError,
    get_report_pipeline_repo,
)

router = APIRouter(prefix="/v1/reports", tags=["reports"])

# Dependency setup for router
repo = MockReportLibraryRepository()
service = LibraryService(repo)

def get_tenant_id(ctx: RequestContext) -> str:
    if not ctx.principal:
        raise ApplicationError(code="unauthorized", message="Authentication required", status_code=401)
    active_scopes = [
        scope for scope in ctx.principal.scopes if scope.status == MembershipStatus.ACTIVE
    ]
    if not active_scopes:
        raise ApplicationError(code="forbidden", message="No active tenant scope", status_code=403)
    return active_scopes[0].tenant_id


@router.get("", response_model=ReportPage)
async def list_reports(
    cursor: Optional[str] = Query(None, max_length=512),
    page_size: int = Query(25, ge=1, le=100),
    ctx: RequestContext = Depends(get_request_context),
):
    """List committed v2 reports in the caller's tenant/user scope."""

    tenant_id = get_tenant_id(ctx)
    try:
        return await get_report_pipeline_repo().list_reports(
            tenant_id=tenant_id,
            user_id=ctx.principal.user_id,
            cursor=cursor,
            page_size=page_size,
        )
    except InvalidReportCursorError as exc:
        raise ApplicationError(status_code=422, code="validation_error", message=str(exc)) from exc


@router.post("/generate", response_model=ReportGenerationSubmission, status_code=202)
async def generate_report(
    request: ReportGenerateRequest,
    x_idempotency_key: str = Header(..., alias="X-Idempotency-Key", min_length=16, max_length=128),
    ctx: RequestContext = Depends(get_request_context),
):
    """Queue a v2 report using a pipeline-version-scoped idempotency key."""

    tenant_id = get_tenant_id(ctx)
    idempotency_key = x_idempotency_key.strip()
    if len(idempotency_key) < 16:
        raise ApplicationError(
            status_code=422,
            code="validation_error",
            message="X-Idempotency-Key must not be blank",
        )
    try:
        return await get_report_pipeline_repo().submit(
            tenant_id=tenant_id,
            user_id=ctx.principal.user_id,
            paper_id=request.paper_id,
            pipeline_version=request.pipeline_version,
            idempotency_key=idempotency_key,
            correlation_id=ctx.correlation_id,
        )
    except ReportPipelineNotFoundError as exc:
        raise ApplicationError(status_code=404, code="not_found", message=str(exc))
    except ReportPipelineConflictError as exc:
        raise ApplicationError(status_code=409, code="conflict", message=str(exc)) from exc


@router.get("/jobs/{job_id}", response_model=ReportPipelineStatus)
async def get_report_generation_status(
    job_id: UUID = Path(...),
    ctx: RequestContext = Depends(get_request_context),
):
    """Return a safe, pollable lifecycle state for one v2 generation job."""

    tenant_id = get_tenant_id(ctx)
    try:
        return await get_report_pipeline_repo().get_status(
            tenant_id=tenant_id, user_id=ctx.principal.user_id, report_id=job_id
        )
    except ReportPipelineNotFoundError as exc:
        raise ApplicationError(status_code=404, code="not_found", message=str(exc))


@router.get("/{report_id}", response_model=ReportArtifactRead)
async def get_report(
    report_id: UUID = Path(...),
    ctx: RequestContext = Depends(get_request_context),
):
    """Read only a committed v2 report; internal plans/checkpoints stay private."""

    tenant_id = get_tenant_id(ctx)
    try:
        return await get_report_pipeline_repo().get_report(
            tenant_id=tenant_id, user_id=ctx.principal.user_id, report_id=report_id
        )
    except ReportPipelineNotFoundError as exc:
        raise ApplicationError(status_code=404, code="not_found", message=str(exc))

@router.delete("/{report_id}", status_code=204)
def delete_report(
    report_id: str,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    ctx: RequestContext = Depends(get_request_context)
):
    try:
        tenant_id = get_tenant_id(ctx)
        user_id = ctx.principal.user_id
        service.delete_report(
            tenant_id=tenant_id,
            user_id=user_id,
            report_id=report_id
        )
    except ValueError as e:
        raise ApplicationError(status_code=404, code="not_found", message=str(e))
    # 204 No Content is returned on success
