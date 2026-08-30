"""Supabase/PostgreSQL runtime composition for the Core service.

The Core uses the database as its source of truth and resolves tenant scope
from server-side memberships.  Client keys are intentionally not used by
this adapter; the database URL and JWT secret are runtime secrets.
"""

from __future__ import annotations

import os
from typing import Any
from uuid import UUID

import asyncpg

from contracts.auth import MembershipStatus, Principal, Role, TenantScope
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
from core_service.infrastructure.settings_runtime import AsyncpgSettingsRepository


class RuntimeConfigurationError(RuntimeError):
    """Raised when a database-backed runtime is missing required settings."""


class AsyncpgMembershipRepository(MembershipRepository):
    """Resolve only active memberships for a verified Supabase subject."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def get_principal(self, user_id: str) -> Principal | None:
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
    value = os.getenv(name, "").strip()
    if not value or value.lower().startswith("replace-with"):
        raise RuntimeConfigurationError(f"{name} must be configured for database runtime")
    return value


def _runtime_mode() -> str:
    mode = os.getenv("CORE_RUNTIME_MODE", "local").strip().lower()
    if mode not in {"local", "production", "test"}:
        raise RuntimeConfigurationError("CORE_RUNTIME_MODE must be local, test, or production")
    return mode


async def configure_core_runtime_from_environment() -> asyncpg.Pool | None:
    """Bind Core auth and report persistence when DATABASE_URL is configured.

    A test that injects auth dependencies owns its in-process composition and
    is left untouched.  A real database runtime always requires a JWT secret;
    production additionally requires the Supabase project URL and verifies
    token expiry.
    """

    if auth_deps_configured():
        return None

    database_url = os.getenv("DATABASE_URL", "").strip()
    mode = _runtime_mode()
    if not database_url:
        if mode == "production":
            raise RuntimeConfigurationError("DATABASE_URL is required in production runtime")
        return None

    jwt_secret = _required_setting("SUPABASE_JWT_SECRET")
    supabase_url = os.getenv("SUPABASE_URL", "").strip()
    if mode == "production" and not supabase_url:
        raise RuntimeConfigurationError("SUPABASE_URL is required in production runtime")

    issuer = os.getenv("SUPABASE_JWT_ISSUER", "").strip() or None
    if mode == "production" and issuer is None and supabase_url:
        issuer = f"{supabase_url.rstrip('/')}/auth/v1"

    pool = await asyncpg.create_pool(database_url)
    set_report_pipeline_repo(AsyncpgReportPipelineRepository(pool))
    set_settings_repo(AsyncpgSettingsRepository(pool))
    set_auth_deps(
        SupabaseTokenVerifier(
            jwt_secret=jwt_secret,
            audience=os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated").strip()
            or "authenticated",
            issuer=issuer,
            require_exp=mode == "production" or os.getenv("SUPABASE_JWT_REQUIRE_EXP", "true").lower()
            in {"1", "true", "yes"},
        ),
        AsyncpgMembershipRepository(pool),
    )
    return pool


def reset_core_runtime() -> None:
    """Restore dependency-injection defaults after a managed app lifespan."""

    set_auth_deps(None, None)
    set_report_pipeline_repo(None)
    set_settings_repo(None)


__all__ = [
    "AsyncpgMembershipRepository",
    "AsyncpgSettingsRepository",
    "RuntimeConfigurationError",
    "configure_core_runtime_from_environment",
    "reset_core_runtime",
]
