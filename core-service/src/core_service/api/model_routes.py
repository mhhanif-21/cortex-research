"""Owner-only model-route API with explicit optimistic concurrency."""

from fastapi import APIRouter, Depends

from contracts.api.v1.model_routes import (
    ModelRoute,
    ModelRoutePatch,
    ModelRouteSet,
)
from contracts.auth import Role
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.infrastructure.model_route_runtime import (
    ModelRouteConflictError,
    get_model_route_repo,
)
from core_service.middleware.errors import ApplicationError


router = APIRouter(prefix="/v1/model-routes", tags=["model-routes"])


def _owner_scope(ctx: RequestContext) -> tuple[str, str]:
    """Resolve an active owner membership; guest configuration is forbidden."""

    if not ctx.principal:
        raise ApplicationError(code="unauthenticated", message="Authentication required", status_code=401)
    owner_scope = next((scope for scope in ctx.principal.scopes if scope.role is Role.OWNER), None)
    if owner_scope is None:
        raise ApplicationError(code="forbidden", message="Owner access is required", status_code=403)
    return owner_scope.tenant_id, ctx.principal.user_id


@router.get("", response_model=ModelRouteSet)
async def get_model_routes(ctx: RequestContext = Depends(get_request_context)) -> ModelRouteSet:
    tenant_id, user_id = _owner_scope(ctx)
    return ModelRouteSet(routes=await get_model_route_repo().get_routes(tenant_id, user_id))


@router.patch("/{route_key}", response_model=ModelRoute)
async def patch_model_route(
    route_key: str,
    patch: ModelRoutePatch,
    ctx: RequestContext = Depends(get_request_context),
) -> ModelRoute:
    tenant_id, user_id = _owner_scope(ctx)
    try:
        return await get_model_route_repo().patch_route(tenant_id, user_id, route_key, patch)
    except ModelRouteConflictError as exc:
        raise ApplicationError(code="conflict", message="Model route changed; refresh and retry", status_code=409) from exc
    except ValueError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc
