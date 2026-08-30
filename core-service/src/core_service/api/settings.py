from fastapi import APIRouter, Depends
from contracts.api.v1 import UserSettings, UserSettingsPatch
from contracts.context import RequestContext
from .dependencies import get_request_context
from ..domain.settings_repository import get_settings_repo, ConflictError
from ..middleware.errors import ApplicationError

router = APIRouter(prefix="/v1/settings", tags=["settings"])

@router.get("", response_model=UserSettings)
async def get_settings(
    ctx: RequestContext = Depends(get_request_context)
):
    if not ctx.principal:
        raise ApplicationError(code="unauthorized", message="Authentication required", status_code=401)
        
    # By default, use the first scope for tenant_id (or some explicit tenant resolution mechanism).
    # Since settings are scoped per user per tenant, we pick the first active tenant if not specified.
    # The requirement says "Settings endpoint is tenant-scoped and authenticated."
    # We will pick the first tenant in scopes for this baseline.
    if not ctx.principal.scopes:
        raise ApplicationError(code="forbidden", message="No active tenant scope", status_code=403)
        
    tenant_id = ctx.principal.scopes[0].tenant_id
    user_id = ctx.principal.user_id
    
    repo = get_settings_repo()
    return await repo.get_settings(tenant_id, user_id)

@router.patch("", response_model=UserSettings)
async def update_settings(
    patch: UserSettingsPatch,
    ctx: RequestContext = Depends(get_request_context)
):
    if not ctx.principal:
        raise ApplicationError(code="unauthorized", message="Authentication required", status_code=401)
        
    if not ctx.principal.scopes:
        raise ApplicationError(code="forbidden", message="No active tenant scope", status_code=403)
        
    tenant_id = ctx.principal.scopes[0].tenant_id
    user_id = ctx.principal.user_id
    
    repo = get_settings_repo()
    try:
        return await repo.update_settings(tenant_id, user_id, patch)
    except ConflictError as e:
        raise ApplicationError(
            code="conflict", 
            message=str(e), 
            status_code=409, 
            details={"base_version": patch.base_version}
        )
