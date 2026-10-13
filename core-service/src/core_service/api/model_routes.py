"""API konfigurasi model-route khusus owner dengan concurrency optimistik eksplisit."""

from fastapi import APIRouter, Depends

from contracts.api.v1.model_routes import (
    ModelRoute,
    ModelRoutePatch,
    ModelRouteSet,
)
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from core_service.api.dependencies import get_request_context, require_owner_tenant
from core_service.infrastructure.model_route_runtime import (
    ModelRouteConflictError,
    get_model_route_repo,
)
from core_service.middleware.errors import ApplicationError


router = APIRouter(prefix="/v1/model-routes", tags=["model-routes"])


@router.get("", response_model=ModelRouteSet)
async def get_model_routes(
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_owner_tenant),
) -> ModelRouteSet:
    """Mengembalikan seluruh model-route milik owner tenant aktif."""

    return ModelRouteSet(routes=await get_model_route_repo().get_routes(scope.tenant_id, ctx.principal.user_id))


@router.patch("/{route_key}", response_model=ModelRoute)
async def patch_model_route(
    route_key: str,
    patch: ModelRoutePatch,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_owner_tenant),
) -> ModelRoute:
    """Mengubah urutan model satu route owner dengan compare-and-swap versi eksplisit."""

    try:
        return await get_model_route_repo().patch_route(scope.tenant_id, ctx.principal.user_id, route_key, patch)
    except ModelRouteConflictError as exc:
        raise ApplicationError(code=ErrorCode.CONFLICT, message="Model route changed; refresh and retry", status_code=409) from exc
    except ValueError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc
