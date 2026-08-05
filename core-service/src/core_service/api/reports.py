from fastapi import APIRouter, Depends, Header
from typing import Optional
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.middleware.errors import ApplicationError
from core_service.domain.library_service import LibraryService
from core_service.domain.library import MockReportLibraryRepository

router = APIRouter(prefix="/v1/reports", tags=["reports"])

# Dependency setup for router
repo = MockReportLibraryRepository()
service = LibraryService(repo)

def get_tenant_id(ctx: RequestContext) -> str:
    if not ctx.principal:
        raise ApplicationError(code="unauthorized", message="Authentication required", status_code=401)
    if not ctx.principal.scopes:
        raise ApplicationError(code="forbidden", message="No active tenant scope", status_code=403)
    return ctx.principal.scopes[0].tenant_id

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
