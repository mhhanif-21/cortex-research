"""Authenticated persistent notification inbox API."""
from typing import Optional
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from core_service.api.dependencies import get_request_context, require_active_tenant
from core_service.middleware.errors import ApplicationError
from core_service.infrastructure.notification_runtime import (
    InvalidNotificationCursorError,
    get_notification_repo,
)

router = APIRouter(prefix="/v1/notifications", tags=["notifications"])

@router.get("")
async def list_notifications(
    cursor: Optional[str] = Query(None, max_length=512),
    page_size: int = Query(25, ge=1, le=100),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Return one keyset page of inbox events with 24-hour routing metadata."""

    try:
        return await get_notification_repo().list_page(
            scope.tenant_id, ctx.principal.user_id, cursor, page_size
        )
    except InvalidNotificationCursorError as exc:
        raise ApplicationError(status_code=422, code=ErrorCode.VALIDATION_ERROR, message=str(exc)) from exc


@router.post("/read-all")
async def mark_all_read(
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
) -> dict[str, int]:
    """Menandai notifikasi belum dibaca sampai batas waktu operasi untuk pengguna aktif."""
    return await get_notification_repo().mark_all_read(
        scope.tenant_id, ctx.principal.user_id
    )

@router.patch("/{notification_id}", status_code=204)
async def mark_read(
    notification_id: UUID,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Mark one scoped inbox event read; repeated calls stay idempotent."""

    try: await get_notification_repo().mark_read(scope.tenant_id, ctx.principal.user_id, notification_id)
    except LookupError as exc: raise ApplicationError(status_code=404, code=ErrorCode.NOT_FOUND, message="notification not found") from exc
