from datetime import date

from fastapi import APIRouter, Depends
from contracts.api.v1 import (
    CategoryCreate,
    CategoryStatePatch,
    ConfigurationCategory,
    ConfigurationSnapshot,
    GoalReplace,
    TopicPlanCreate,
    TopicReplace,
    UserSettings,
    UserSettingsPatch,
)
from contracts.context import RequestContext
from .dependencies import get_request_context
from ..domain.settings_repository import get_settings_repo, ConflictError
from ..infrastructure.configuration_runtime import (
    ConfigurationConflictError,
    get_configuration_repo,
)
from ..middleware.errors import ApplicationError

router = APIRouter(prefix="/v1/settings", tags=["settings"])


def _scope(ctx: RequestContext) -> tuple[str, str]:
    if not ctx.principal:
        raise ApplicationError(code="unauthorized", message="Authentication required", status_code=401)
    if not ctx.principal.scopes:
        raise ApplicationError(code="forbidden", message="No active tenant scope", status_code=403)
    return ctx.principal.scopes[0].tenant_id, ctx.principal.user_id

@router.get("", response_model=UserSettings)
async def get_settings(
    ctx: RequestContext = Depends(get_request_context)
):
    tenant_id, user_id = _scope(ctx)
    
    repo = get_settings_repo()
    return await repo.get_settings(tenant_id, user_id)

@router.patch("", response_model=UserSettings)
async def update_settings(
    patch: UserSettingsPatch,
    ctx: RequestContext = Depends(get_request_context)
):
    tenant_id, user_id = _scope(ctx)
    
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
    except ValueError as exc:
        raise ApplicationError(
            code="validation_error", message=str(exc), status_code=422
        ) from exc


@router.get("/configuration", response_model=ConfigurationSnapshot)
async def get_configuration(
    ctx: RequestContext = Depends(get_request_context),
) -> ConfigurationSnapshot:
    """Return the durable settings editor projection for the active scope."""

    tenant_id, user_id = _scope(ctx)
    return ConfigurationSnapshot.model_validate(
        await get_configuration_repo().get_configuration(tenant_id, user_id)
    )


@router.post("/categories", response_model=ConfigurationCategory, status_code=201)
async def create_category(
    body: CategoryCreate,
    ctx: RequestContext = Depends(get_request_context),
) -> ConfigurationCategory:
    """Create a category inside the authenticated tenant/user boundary."""

    tenant_id, user_id = _scope(ctx)
    try:
        return ConfigurationCategory.model_validate(
            await get_configuration_repo().create_category(
                tenant_id,
                user_id,
                body.name,
                body.description,
            )
        )
    except ValueError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc


@router.put("/goals")
async def replace_goal(body: GoalReplace, ctx: RequestContext = Depends(get_request_context)):
    tenant_id, user_id = _scope(ctx)
    try:
        goal_id = await get_configuration_repo().replace_goal(tenant_id, user_id, body.goal_text)
    except ValueError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc
    return {"goal_id": goal_id}


@router.patch("/categories/{category_id}", status_code=204)
async def update_category(category_id: str, body: CategoryStatePatch, ctx: RequestContext = Depends(get_request_context)):
    tenant_id, user_id = _scope(ctx)
    try:
        await get_configuration_repo().set_category_state(
            tenant_id, user_id, category_id, locked=body.is_locked, archived=body.archived
        )
    except LookupError as exc:
        raise ApplicationError(code="not_found", message="Category not found", status_code=404) from exc
    except ValueError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc


@router.put("/topics", status_code=204)
async def replace_topics(body: TopicReplace, ctx: RequestContext = Depends(get_request_context)):
    tenant_id, user_id = _scope(ctx)
    try:
        await get_configuration_repo().replace_topics(tenant_id, user_id, body.category_ids)
    except ValueError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc


@router.put("/topics/{category_id}/pin", status_code=204)
async def pin_topic(category_id: str, ctx: RequestContext = Depends(get_request_context)):
    tenant_id, user_id = _scope(ctx)
    try:
        await get_configuration_repo().pin(tenant_id, user_id, category_id)
    except ValueError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc


@router.post("/plans")
async def create_plan(body: TopicPlanCreate, ctx: RequestContext = Depends(get_request_context)):
    tenant_id, user_id = _scope(ctx)
    try:
        plan_id = await get_configuration_repo().create_plan(
            tenant_id, user_id, body.start_date, body.end_date, body.category_ids, body.generation_config
        )
    except ConfigurationConflictError as exc:
        raise ApplicationError(code="conflict", message=str(exc), status_code=409) from exc
    except ValueError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc
    return {"plan_id": plan_id}


@router.get("/effective-topics")
async def effective_topics(local_date: date, ctx: RequestContext = Depends(get_request_context)):
    tenant_id, user_id = _scope(ctx)
    return await get_configuration_repo().effective_topics(tenant_id, user_id, local_date)
