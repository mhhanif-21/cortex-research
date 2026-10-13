"""Endpoint pengaturan pengguna, kategori, topik, dan format laporan."""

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
from contracts.api.v1.settings import CategoryCatalog, CategorySelectionReplace
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from .dependencies import get_request_context, require_active_tenant
from ..domain.settings_repository import get_settings_repo, ConflictError
from ..infrastructure.category_catalog_runtime import load_arxiv_catalog
from ..infrastructure.configuration_runtime import (
    ConfigurationConflictError,
    get_configuration_repo,
)
from ..middleware.errors import ApplicationError

router = APIRouter(prefix="/v1/settings", tags=["settings"])


@router.get("", response_model=UserSettings)
async def get_settings(
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Mengambil pengaturan pengguna pada tenant aktif."""
    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    
    repo = get_settings_repo()
    return await repo.get_settings(tenant_id, user_id)

@router.patch("", response_model=UserSettings)
async def update_settings(
    patch: UserSettingsPatch,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Memperbarui pengaturan pengguna secara parsial."""
    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    
    repo = get_settings_repo()
    try:
        return await repo.update_settings(tenant_id, user_id, patch)
    except ConflictError as e:
        raise ApplicationError(
            code=ErrorCode.CONFLICT, 
            message=str(e), 
            status_code=409, 
            details={"base_version": patch.base_version}
        )
    except ValueError as exc:
        raise ApplicationError(
            code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422
        ) from exc


@router.get("/configuration", response_model=ConfigurationSnapshot)
async def get_configuration(
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
) -> ConfigurationSnapshot:
    """Return the durable settings editor projection for the active scope."""

    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    return ConfigurationSnapshot.model_validate(
        await get_configuration_repo().get_configuration(tenant_id, user_id)
    )


@router.get("/categories/catalog", response_model=CategoryCatalog)
async def get_category_catalog(
    _scope: TenantScope = Depends(require_active_tenant),
) -> CategoryCatalog:
    """Mengembalikan katalog kategori sistem dua tingkat dari sumber dinamis arXiv."""

    groups, source = await load_arxiv_catalog()
    return CategoryCatalog.model_validate(
        {
            "source": source,
            "groups": [
                {
                    "key": group.key,
                    "name": group.name,
                    "subcategories": [
                        {
                            "key": subcategory.key,
                            "name": subcategory.name,
                            "arxiv_category": subcategory.arxiv_category,
                        }
                        for subcategory in group.subcategories
                    ],
                }
                for group in groups
            ],
        }
    )


@router.put("/categories/selection", status_code=204)
async def replace_category_selection(
    body: CategorySelectionReplace,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
) -> None:
    """Mengganti seluruh slot aktif dengan pilihan subkategori sistem pengguna."""

    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    try:
        await get_configuration_repo().replace_selection(tenant_id, user_id, body.subcategory_keys)
    except ValueError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc


@router.post("/categories", response_model=ConfigurationCategory, status_code=201)
async def create_category(
    body: CategoryCreate,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
) -> ConfigurationCategory:
    """Create a category inside the authenticated tenant/user boundary."""

    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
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
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc


@router.put("/goals")
async def replace_goal(
    body: GoalReplace,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Mengganti teks goal riset pengguna."""
    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    try:
        goal_id = await get_configuration_repo().replace_goal(tenant_id, user_id, body.goal_text)
    except ValueError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc
    return {"goal_id": goal_id}


@router.patch("/categories/{category_id}", status_code=204)
async def update_category(
    category_id: str,
    body: CategoryStatePatch,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Memperbarui status penguncian atau pengarsipan kategori."""
    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    try:
        await get_configuration_repo().set_category_state(
            tenant_id, user_id, category_id, locked=body.is_locked, archived=body.archived
        )
    except LookupError as exc:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message="Category not found", status_code=404) from exc
    except ValueError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc


@router.put("/topics", status_code=204)
async def replace_topics(
    body: TopicReplace,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Mengganti daftar topik kategori pengguna."""
    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    try:
        await get_configuration_repo().replace_topics(tenant_id, user_id, body.category_ids)
    except ValueError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc


@router.put("/topics/{category_id}/pin", status_code=204)
async def pin_topic(
    category_id: str,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Menyematkan kategori topik tertentu bagi pengguna."""
    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    try:
        await get_configuration_repo().pin(tenant_id, user_id, category_id)
    except ValueError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc


@router.post("/plans")
async def create_plan(
    body: TopicPlanCreate,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Membuat rencana topik baru untuk pengguna."""
    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    try:
        plan_id = await get_configuration_repo().create_plan(
            tenant_id, user_id, body.start_date, body.end_date, body.category_ids, body.generation_config
        )
    except ConfigurationConflictError as exc:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(exc), status_code=409) from exc
    except ValueError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc
    return {"plan_id": plan_id}


@router.get("/effective-topics")
async def effective_topics(
    local_date: date,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Mengambil topik efektif pengguna pada tanggal lokal tertentu."""
    tenant_id, user_id = scope.tenant_id, ctx.principal.user_id
    return await get_configuration_repo().effective_topics(tenant_id, user_id, local_date)
