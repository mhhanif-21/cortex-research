"""Authenticated persistent notification inbox API."""
from uuid import UUID
from fastapi import APIRouter, Depends
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.middleware.errors import ApplicationError
from core_service.api.reports import get_tenant_id
from core_service.infrastructure.notification_runtime import get_notification_repo

router = APIRouter(prefix="/v1/notifications", tags=["notifications"])

@router.get("")
async def list_notifications(ctx: RequestContext = Depends(get_request_context)):
    return {"items": await get_notification_repo().list(get_tenant_id(ctx), ctx.principal.user_id)}

@router.patch("/{notification_id}", status_code=204)
async def mark_read(notification_id: UUID, ctx: RequestContext = Depends(get_request_context)):
    try: await get_notification_repo().mark_read(get_tenant_id(ctx), ctx.principal.user_id, notification_id)
    except LookupError as exc: raise ApplicationError(status_code=404, code="not_found", message="notification not found") from exc
