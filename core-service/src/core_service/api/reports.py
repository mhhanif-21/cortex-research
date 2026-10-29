"""Endpoint pustaka laporan, unduhan aset, dan operasi terkait."""

from fastapi import APIRouter, Depends, Header, Path, Query
from fastapi.responses import RedirectResponse
from typing import Optional
from datetime import datetime
from uuid import UUID
from contracts.api.v1.report_pipeline import (
    PipelineVersion,
    RatingRequest,
    ReportArtifactRead,
    ReportGenerateRequest,
    ReportGenerationSubmission,
    ReportPage,
    ReportFacets,
    ReportPipelineStatus,
    ReportSort,
)
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from core_service.api.dependencies import get_request_context, require_active_tenant
from core_service.middleware.errors import ApplicationError
from core_service.domain.report_pipeline_repository import (
    InvalidReportCursorError,
    ReportPipelineConflictError,
    ReportPipelineNotFoundError,
    get_report_pipeline_repo,
)

router = APIRouter(prefix="/v1/reports", tags=["reports"])


@router.get("", response_model=ReportPage)
async def list_reports(
    cursor: Optional[str] = Query(None, max_length=512),
    page_size: int = Query(25, ge=1, le=100),
    keyword: Optional[str] = Query(None, max_length=200),
    contribution_type: Optional[str] = Query(None, max_length=100),
    min_rating: Optional[int] = Query(None, ge=1, le=10),
    category: Optional[str] = Query(None, max_length=100),
    relevance_tag: Optional[str] = Query(None, max_length=100),
    status: Optional[str] = Query(None, max_length=50),
    generated_from: Optional[datetime] = None,
    generated_to: Optional[datetime] = None,
    pipeline_version: Optional[PipelineVersion] = None,
    sort: ReportSort = "newest",
    group_by_paper: bool = False,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Mendaftar laporan atau paper dengan filter dan cursor pada scope pemanggil."""

    tenant_id = scope.tenant_id
    try:
        grouping = {"group_by_paper": True} if group_by_paper else {}
        return await get_report_pipeline_repo().list_reports(
            tenant_id=tenant_id,
            user_id=ctx.principal.user_id,
            cursor=cursor,
            page_size=page_size,
            keyword=keyword,
            contribution_type=contribution_type,
            min_rating=min_rating,
            category=category,
            relevance_tag=relevance_tag,
            status=status,
            generated_from=generated_from,
            generated_to=generated_to,
            pipeline_version=pipeline_version,
            sort=sort,
            **grouping,
        )
    except InvalidReportCursorError as exc:
        raise ApplicationError(status_code=422, code=ErrorCode.VALIDATION_ERROR, message=str(exc)) from exc


@router.get("/facets", response_model=ReportFacets)
async def list_report_facets(
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Mengembalikan kategori dan format yang tersedia di seluruh pustaka pemanggil."""
    return await get_report_pipeline_repo().list_facets(
        tenant_id=scope.tenant_id, user_id=ctx.principal.user_id
    )


@router.post("/generate", response_model=ReportGenerationSubmission, status_code=202)
async def generate_report(
    request: ReportGenerateRequest,
    x_idempotency_key: str = Header(..., alias="X-Idempotency-Key", min_length=16, max_length=128),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Queue a v2 report using a pipeline-version-scoped idempotency key."""

    tenant_id = scope.tenant_id
    idempotency_key = x_idempotency_key.strip()
    if len(idempotency_key) < 16:
        raise ApplicationError(
            status_code=422,
            code=ErrorCode.VALIDATION_ERROR,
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
        raise ApplicationError(status_code=404, code=ErrorCode.NOT_FOUND, message=str(exc))
    except ReportPipelineConflictError as exc:
        raise ApplicationError(status_code=409, code=ErrorCode.CONFLICT, message=str(exc)) from exc


@router.get("/jobs/{job_id}", response_model=ReportPipelineStatus)
async def get_report_generation_status(
    job_id: UUID = Path(...),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Return a safe, pollable lifecycle state for one v2 generation job."""

    tenant_id = scope.tenant_id
    try:
        return await get_report_pipeline_repo().get_status(
            tenant_id=tenant_id, user_id=ctx.principal.user_id, report_id=job_id
        )
    except ReportPipelineNotFoundError as exc:
        raise ApplicationError(status_code=404, code=ErrorCode.NOT_FOUND, message=str(exc))


@router.post("/jobs/{job_id}/retry", response_model=ReportPipelineStatus)
async def retry_report_generation(
    job_id: UUID = Path(...),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Trigger immediate manual retry for an eligible retryable job."""

    tenant_id = scope.tenant_id
    try:
        return await get_report_pipeline_repo().retry_job(
            tenant_id=tenant_id,
            user_id=ctx.principal.user_id,
            job_id=job_id,
            correlation_id=ctx.correlation_id,
        )
    except ReportPipelineNotFoundError as exc:
        raise ApplicationError(status_code=404, code=ErrorCode.NOT_FOUND, message=str(exc)) from exc
    except ReportPipelineConflictError as exc:
        raise ApplicationError(status_code=409, code=ErrorCode.CONFLICT, message=str(exc)) from exc



@router.get("/{report_id}", response_model=ReportArtifactRead)
async def get_report(
    report_id: UUID = Path(...),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Read only a committed v2 report; internal plans/checkpoints stay private."""

    tenant_id = scope.tenant_id
    try:
        return await get_report_pipeline_repo().get_report(
            tenant_id=tenant_id, user_id=ctx.principal.user_id, report_id=report_id
        )
    except ReportPipelineNotFoundError as exc:
        raise ApplicationError(status_code=404, code=ErrorCode.NOT_FOUND, message=str(exc))


@router.get("/{report_id}/assets/{asset_id}", status_code=307)
async def get_report_asset(
    report_id: UUID = Path(...),
    asset_id: UUID = Path(...),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Authorize the report manifest first, then redirect to a bounded private URL."""

    tenant_id = scope.tenant_id
    try:
        signed_url = await get_report_pipeline_repo().get_asset_redirect(
            tenant_id=tenant_id, user_id=ctx.principal.user_id,
            report_id=report_id, asset_id=asset_id,
        )
    except ReportPipelineNotFoundError as exc:
        # Deliberately indistinguishable for missing and cross-tenant assets.
        raise ApplicationError(status_code=404, code=ErrorCode.NOT_FOUND, message="report asset not found") from exc
    return RedirectResponse(url=signed_url, status_code=307)

@router.delete("/{report_id}", status_code=204)
async def delete_report(
    report_id: UUID,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Menghapus laporan milik tenant berdasarkan id laporan."""
    try:
        tenant_id = scope.tenant_id
        user_id = ctx.principal.user_id
        await get_report_pipeline_repo().delete_report(tenant_id=tenant_id, user_id=user_id, report_id=report_id)
    except ReportPipelineNotFoundError as e:
        raise ApplicationError(status_code=404, code=ErrorCode.NOT_FOUND, message=str(e))


@router.put("/{report_id}/rating")
async def rate_report(
    report_id: UUID,
    request: RatingRequest,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Persist one idempotent 1-10 rating from the canonical JSON body."""

    tenant_id = scope.tenant_id
    try:
        saved = await get_report_pipeline_repo().rate_report(tenant_id=tenant_id, user_id=ctx.principal.user_id, report_id=report_id, score=request.score)
    except ReportPipelineNotFoundError as exc:
        raise ApplicationError(status_code=404, code=ErrorCode.NOT_FOUND, message=str(exc)) from exc
    return {"report_id": str(report_id), "score": saved}
