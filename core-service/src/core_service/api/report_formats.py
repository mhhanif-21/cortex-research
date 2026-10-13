"""Endpoint untuk membaca format laporan tersimpan per paper."""

from uuid import UUID

from fastapi import APIRouter, Depends, Path

from contracts.api.v1.report_pipeline import ReportFormats
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from core_service.api.dependencies import get_request_context, require_active_tenant
from core_service.domain.report_pipeline_repository import (
    ReportPipelineNotFoundError,
    get_report_pipeline_repo,
)
from core_service.middleware.errors import ApplicationError

router = APIRouter(prefix="/v1/papers", tags=["reports"])


@router.get("/{paper_id}/report-formats", response_model=ReportFormats)
async def list_paper_report_formats(
    paper_id: UUID = Path(...),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
) -> ReportFormats:
    """Kembalikan format report selesai yang terlihat dalam scope aktif."""
    try:
        return await get_report_pipeline_repo().list_paper_formats(
            tenant_id=scope.tenant_id,
            user_id=ctx.principal.user_id,
            paper_id=paper_id,
        )
    except ReportPipelineNotFoundError as exc:
        raise ApplicationError(
            status_code=404, code=ErrorCode.NOT_FOUND, message="paper not found"
        ) from exc
