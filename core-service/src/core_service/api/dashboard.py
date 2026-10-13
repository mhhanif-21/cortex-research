"""Endpoint ringkasan dashboard untuk pengguna pada tenant aktif."""

from fastapi import APIRouter, Depends

from contracts.api.v1.dashboard import DashboardSummary
from contracts.auth import TenantScope
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context, require_active_tenant
from core_service.infrastructure.dashboard_runtime import get_dashboard_repo


router = APIRouter(prefix="/v1/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
async def get_dashboard_summary(
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
) -> DashboardSummary:
    """Mengembalikan hitungan status sepanjang waktu hanya untuk principal terautentikasi."""
    return await get_dashboard_repo().get_summary(scope.tenant_id, ctx.principal.user_id)
