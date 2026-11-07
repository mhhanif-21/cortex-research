"""Komposisi runtime Supabase/PostgreSQL untuk layanan Core."""

from __future__ import annotations

import os
from typing import Any
from uuid import UUID, uuid4

import asyncpg
import httpx

from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from contracts.runtime_guard import (
    ProductionBindingConfigurationError,
    validate_production_binding,
)
from core_service.api.dependencies import (
    MembershipRepository,
    SupabaseTokenVerifier,
    auth_deps_configured,
    set_auth_deps,
)
from core_service.domain.report_pipeline_repository import (
    AsyncpgReportPipelineRepository,
    set_report_pipeline_repo,
)
from core_service.domain.settings_repository import set_settings_repo
from core_service.domain.paper_repository import set_paper_read_repo
from core_service.domain.daily_list_generation import set_daily_list_generation_repo
from core_service.infrastructure.daily_list_generation_runtime import AsyncpgDailyListGenerationRepository
from core_service.domain.triage_service import PersistentTriageService, set_triage_service
from core_service.infrastructure.paper_runtime import AsyncpgPaperRepository
from core_service.infrastructure.dashboard_runtime import AsyncpgDashboardRepository, set_dashboard_repo
from core_service.infrastructure.database_settings import CORE_DATABASE_SERVER_SETTINGS
from core_service.infrastructure.triage_runtime import AsyncpgTriageRepository
from core_service.infrastructure.settings_runtime import AsyncpgSettingsRepository
from core_service.infrastructure.configuration_runtime import (
    AsyncpgConfigurationRepository,
    set_configuration_repo,
)
from core_service.infrastructure.notification_runtime import AsyncpgNotificationRepository, set_notification_repo
from core_service.infrastructure.model_route_runtime import AsyncpgModelRouteRepository, set_model_route_repo
from core_service.infrastructure.manual_arxiv_runtime import AsyncpgManualArxivRepository, ArxivLiveMetadataAdapter, ManualArxivService
from core_service.infrastructure.private_asset_storage import SupabasePrivateAssetGateway
from core_service.api.manual_arxiv import set_manual_arxiv_service


class RuntimeConfigurationError(RuntimeError):
    """Raised when a database-backed runtime is missing required settings."""


_DURABLE_CAPABILITY_BINDINGS = {
    "papers": "asyncpg-paper-daily",
    "triage": "asyncpg-triage-audit",
    "settings": "asyncpg-settings-configuration",
    "library": "asyncpg-report-library-notifications",
    "model-routes": "asyncpg-model-routes",
    "personalization-models": "asyncpg-personalization-models-private-storage",
    "manual-arxiv": "asyncpg-manual-arxiv",
    "custom-search": "asyncpg-custom-search",
}


class AsyncpgMembershipRepository(MembershipRepository):
    """Resolve only active memberships for a verified Supabase subject."""

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgMembershipRepository."""
        self._pool = pool

    async def get_principal(self, user_id: str) -> Principal | None:
        """Mengambil principal beserta cakupan tenant dari database."""
        try:
            user_uuid = UUID(user_id)
        except (TypeError, ValueError):
            return None

        rows = await self._pool.fetch(
            """
            SELECT tenant_id, role, status
            FROM memberships
            WHERE user_id = $1 AND status = 'active'
            ORDER BY tenant_id
            """,
            user_uuid,
        )
        scopes = [
            TenantScope(
                tenant_id=str(row["tenant_id"]),
                role=Role(str(row["role"])),
                status=MembershipStatus(str(row["status"])),
            )
            for row in rows
        ]
        if not scopes:
            return None
        return Principal(user_id=str(user_uuid), scopes=scopes)


def _required_setting(name: str) -> str:
    """Membaca konfigurasi wajib dan menolak nilai environment yang kosong."""
    value = os.getenv(name, "").strip()
    if not value or value.lower().startswith("replace-with"):
        raise RuntimeConfigurationError(f"{name} must be configured for database runtime")
    return value


def _runtime_mode() -> str:
    """Menentukan mode runtime yang tervalidasi dari konfigurasi environment."""
    mode = os.getenv("CORE_RUNTIME_MODE", "local").strip().lower()
    if mode not in {"local", "production", "test"}:
        raise RuntimeConfigurationError("CORE_RUNTIME_MODE must be local, test, or production")
    return mode


def core_runtime_mode() -> str:
    """Expose the validated runtime mode to the application composition root."""
    return _runtime_mode()


def enabled_core_capabilities() -> frozenset[str]:
    """Return explicitly configured production capabilities without a permissive default."""
    raw = os.getenv("CORE_ENABLED_CAPABILITIES", "")
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def validate_core_runtime_configuration(
    runtime_mode: str | None = None,
    capabilities: frozenset[str] | None = None,
) -> None:
    """Menolak binding repository nonproduksi sebelum startup Core membuka pool dan layanan privat."""

    mode = runtime_mode or _runtime_mode()
    try:
        validate_production_binding(
            runtime_mode=mode,
            binding_name="CORE_REPOSITORY_BINDING",
            binding_value=os.getenv("CORE_REPOSITORY_BINDING", ""),
        )
        validate_production_binding(
            runtime_mode=mode,
            binding_name="CORE_PROVIDER_MODE",
            binding_value=os.getenv("CORE_PROVIDER_MODE", ""),
        )
    except ProductionBindingConfigurationError as exc:
        raise RuntimeConfigurationError(str(exc)) from exc
    if mode != "production":
        return

    capabilities = capabilities if capabilities is not None else enabled_core_capabilities()
    if not capabilities:
        raise RuntimeConfigurationError("CORE_ENABLED_CAPABILITIES must explicitly enable durable capabilities")
    unknown = capabilities.difference(_DURABLE_CAPABILITY_BINDINGS)
    if unknown:
        raise RuntimeConfigurationError(
            f"active Core capability has no durable adapter binding: {', '.join(sorted(unknown))}"
        )
    repository_bindings = {
        value.strip().casefold()
        for value in os.getenv("CORE_REPOSITORY_BINDING", "").split(",")
        if value.strip()
    }
    for capability in capabilities:
        expected_binding = _DURABLE_CAPABILITY_BINDINGS[capability]
        if expected_binding not in repository_bindings:
            raise RuntimeConfigurationError(
                f"active Core capability '{capability}' requires {expected_binding}"
            )
    provider_mode = os.getenv("CORE_PROVIDER_MODE", "").strip().casefold()
    if ("manual-arxiv" in capabilities or "custom-search" in capabilities) and provider_mode != "arxiv":
        if "manual-arxiv" in capabilities:
            raise RuntimeConfigurationError("manual-arxiv requires CORE_PROVIDER_MODE=arxiv")
        raise RuntimeConfigurationError("custom-search requires CORE_PROVIDER_MODE=arxiv")
    if "manual-arxiv" not in capabilities and "custom-search" not in capabilities and provider_mode != "disabled":
        raise RuntimeConfigurationError("CORE_PROVIDER_MODE must be disabled when no provider capability is enabled")


async def configure_core_runtime_from_environment(
    runtime_mode: str | None = None,
    capabilities: frozenset[str] | None = None,
    *, http_client: httpx.AsyncClient | None = None,
) -> asyncpg.Pool | None:
    """Mengikat autentikasi dan repository PostgreSQL sesuai mode runtime tanpa mengganti injeksi test yang eksplisit."""

    mode = runtime_mode or _runtime_mode()
    capabilities = capabilities if capabilities is not None else enabled_core_capabilities()
    validate_core_runtime_configuration(mode, capabilities)
    if auth_deps_configured():
        return None

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        if mode == "production":
            raise RuntimeConfigurationError("DATABASE_URL is required in production runtime")
        return None

    supabase_url = os.getenv("SUPABASE_URL", "").strip()
    if mode == "production" and not supabase_url:
        raise RuntimeConfigurationError("SUPABASE_URL is required in production runtime")

    issuer = os.getenv("SUPABASE_JWT_ISSUER", "").strip() or None
    if mode == "production" and issuer is None and supabase_url:
        issuer = f"{supabase_url.rstrip('/')}/auth/v1"

    verifier_kwargs: dict[str, Any]
    if mode == "production":
        # Current Supabase signing keys are asymmetric. Production verifies
        # ES256 by kid through the public JWKS endpoint and never accepts the
        # legacy shared secret on this path.
        verifier_kwargs = {
            "jwks_url": f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
        }
    else:
        verifier_kwargs = {"jwt_secret": _required_setting("SUPABASE_JWT_SECRET")}
    token_verifier = SupabaseTokenVerifier(
        **verifier_kwargs,
        audience=os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated").strip()
        or "authenticated",
        issuer=issuer,
        require_exp=mode == "production" or os.getenv("SUPABASE_JWT_REQUIRE_EXP", "true").lower()
        in {"1", "true", "yes"},
    )

    pool = await asyncpg.create_pool(
        database_url,
        min_size=1,
        max_size=3,
        server_settings=CORE_DATABASE_SERVER_SETTINGS,
    )
    asset_gateway = None
    try:
        from core_service.infrastructure.runtime_bindings import set_runtime_binding
        set_runtime_binding("database_pool", pool)
        if "papers" in capabilities:
            set_paper_read_repo(AsyncpgPaperRepository(pool))
            set_dashboard_repo(AsyncpgDashboardRepository(pool))
            set_daily_list_generation_repo(AsyncpgDailyListGenerationRepository(pool))
        if "triage" in capabilities:
            triage_repository = AsyncpgTriageRepository(pool, _required_setting("UNDO_SECRET_KEY"))
            set_triage_service(PersistentTriageService(triage_repository, uuid4))
        if "library" in capabilities:
            asset_gateway = SupabasePrivateAssetGateway.from_environment(client=http_client) if mode == "production" else None
            set_runtime_binding("private_asset_gateway", asset_gateway)
            set_report_pipeline_repo(AsyncpgReportPipelineRepository(pool, asset_gateway=asset_gateway))
            set_notification_repo(AsyncpgNotificationRepository(pool))
        if "settings" in capabilities:
            set_settings_repo(AsyncpgSettingsRepository(pool))
            set_configuration_repo(AsyncpgConfigurationRepository(pool))
        if "model-routes" in capabilities:
            set_model_route_repo(AsyncpgModelRouteRepository(pool))
        if "personalization-models" in capabilities:
            from core_service.infrastructure.onnx_model_runtime import (
                AsyncpgModelArtifactRepository,
                PersonalizationModelService,
                SupabasePrivateModelStorage,
                set_personalization_model_service,
            )

            if mode != "production":
                raise RuntimeConfigurationError("personalization models require production private Storage configuration")
            set_personalization_model_service(
                PersonalizationModelService(AsyncpgModelArtifactRepository(pool), SupabasePrivateModelStorage.from_environment())
            )
        if "manual-arxiv" in capabilities:
            raw_limit = os.getenv("MANUAL_REPORT_DAILY_QUOTA", "").strip()
            if not raw_limit:
                raise RuntimeConfigurationError("MANUAL_REPORT_DAILY_QUOTA is required for manual-arxiv")
            try:
                daily_limit = int(raw_limit)
                repository = AsyncpgManualArxivRepository(pool, daily_limit)
            except ValueError as exc:
                raise RuntimeConfigurationError("MANUAL_REPORT_DAILY_QUOTA must be an integer from 1 to 100") from exc
            set_manual_arxiv_service(ManualArxivService(repository, ArxivLiveMetadataAdapter()))
        if "custom-search" in capabilities:
            from core_service.infrastructure.custom_search_runtime import AsyncpgCustomSearchRepository, CustomSearchService
            from core_service.api.custom_search import set_custom_search_service
            set_custom_search_service(
                CustomSearchService(AsyncpgCustomSearchRepository(pool), ArxivLiveMetadataAdapter())
            )
        set_auth_deps(
            token_verifier,
            AsyncpgMembershipRepository(pool),
        )
    except BaseException:
        try:
            if asset_gateway is not None:
                await asset_gateway.aclose()
        finally:
            await pool.close()
        raise
    return pool


def reset_core_runtime() -> None:
    """Restore dependency-injection defaults after a managed app lifespan."""

    from core_service.infrastructure.runtime_bindings import set_runtime_binding
    set_runtime_binding("database_pool", None)
    set_runtime_binding("private_asset_gateway", None)
    set_auth_deps(None, None)
    set_paper_read_repo(None)
    set_dashboard_repo(None)
    set_daily_list_generation_repo(None)
    set_triage_service(None)
    set_report_pipeline_repo(None)
    set_notification_repo(None)
    set_settings_repo(None)
    set_configuration_repo(None)
    set_model_route_repo(None)
    from core_service.infrastructure.onnx_model_runtime import set_personalization_model_service
    set_personalization_model_service(None)
    set_manual_arxiv_service(None)
    from core_service.api.custom_search import set_custom_search_service
    set_custom_search_service(None)


__all__ = [
    "AsyncpgMembershipRepository",
    "AsyncpgPaperRepository",
    "AsyncpgSettingsRepository",
    "AsyncpgConfigurationRepository",
    "RuntimeConfigurationError",
    "configure_core_runtime_from_environment",
    "core_runtime_mode",
    "enabled_core_capabilities",
    "reset_core_runtime",
    "validate_core_runtime_configuration",
]
