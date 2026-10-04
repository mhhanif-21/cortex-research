"""Idempotently seed the approved owner profile for an existing Auth UUID.

This is an operator-only command. It never creates credentials and rejects a
target that is not the explicitly configured owner UUID or that already has an
unsafe membership shape. The database transaction is intentionally narrow so
that a failed validation rolls back every domain-row change.
"""

from __future__ import annotations

import argparse
import asyncio
import os
from typing import Any
from uuid import UUID

import asyncpg

from core_service.infrastructure.profile_seed import (
    _ensure_categories,
    _ensure_goal,
    _ensure_profile,
    _ensure_settings,
    _ensure_topic_slots,
    _required_uuid,
    _resolve_owner_membership,
    DEFAULT_FETCH_TIME,
    DEFAULT_GENERATION_CONFIG,
    DEFAULT_NOTIFICATION_TIME,
    DEFAULT_PERSONALIZATION_CONFIG,
    DEFAULT_TIMEZONE,
    OWNER_PROFILE_SEED,
    ProfileBootstrapError,
    ProfileBootstrapResult,
)


async def bootstrap_owner_profile(
    pool: Any,
    owner_user_id: UUID,
    *,
    authorized_owner_user_id: UUID,
    display_name: str | None = None,
) -> ProfileBootstrapResult:
    """Seed one authorized Auth user in a single idempotent database transaction.

    Args:
        pool: Production asyncpg pool backed by PostgreSQL/Supabase.
        owner_user_id: Existing ``auth.users.id`` to seed.
        authorized_owner_user_id: Independently configured allowed owner UUID.
        display_name: Optional initial value, preserved after the first insert.

    Raises:
        ProfileBootstrapError: If authorization, Auth identity, membership shape,
            tenant scope, or an existing seed row is unsafe.
    """

    if owner_user_id != authorized_owner_user_id:
        raise ProfileBootstrapError("target user is not the configured bootstrap owner")

    async with pool.acquire() as conn:
        async with conn.transaction():
            auth_user = await conn.fetchrow(
                "SELECT id FROM auth.users WHERE id = $1 FOR UPDATE",
                owner_user_id,
            )
            if auth_user is None:
                raise ProfileBootstrapError("configured Auth user was not found")

            tenant_id, membership_created = await _resolve_owner_membership(conn, owner_user_id)
            await _ensure_profile(conn, owner_user_id, display_name)
            settings_created = await _ensure_settings(conn, tenant_id, owner_user_id)
            goal_created = await _ensure_goal(conn, tenant_id, owner_user_id)
            category_ids = await _ensure_categories(conn, tenant_id, owner_user_id)
            await _ensure_topic_slots(conn, tenant_id, owner_user_id, category_ids)
            from core_service.infrastructure.daily_schedule_coordinator import sync_user_schedules
            await sync_user_schedules(conn, tenant_id, owner_user_id)

            return ProfileBootstrapResult(
                tenant_id=tenant_id,
                category_count=len(category_ids),
                active_topic_count=len(OWNER_PROFILE_SEED.active_topic_slots),
                membership_created=membership_created,
                settings_created=settings_created,
                goal_created=goal_created,
            )


async def _run_from_cli(args: argparse.Namespace) -> None:
    """Run the one-time command without printing user identity or credentials."""

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ProfileBootstrapError("DATABASE_URL is required")
    authorized_owner_user_id = _required_uuid(
        os.getenv("OWNER_BOOTSTRAP_USER_ID", ""), "OWNER_BOOTSTRAP_USER_ID"
    )
    pool = await asyncpg.create_pool(database_url, min_size=1, max_size=2)
    try:
        result = await bootstrap_owner_profile(
            pool,
            _required_uuid(args.user_id, "user_id"),
            authorized_owner_user_id=authorized_owner_user_id,
            display_name=args.display_name,
        )
    finally:
        await pool.close()

    print(
        "PROFILE_BOOTSTRAP_OK "
        f"categories={result.category_count} "
        f"active_topics={result.active_topic_count} "
        f"membership_created={result.membership_created} "
        f"settings_created={result.settings_created} "
        f"goal_created={result.goal_created}"
    )


def _parse_args() -> argparse.Namespace:
    """Parse non-secret operator input; the owner UUID is never echoed."""

    parser = argparse.ArgumentParser(
        description="Seed one configured owner profile from an existing Auth UUID."
    )
    parser.add_argument("--user-id", required=True, help="Existing Supabase Auth user UUID")
    parser.add_argument("--display-name")
    return parser.parse_args()


if __name__ == "__main__":
    try:
        asyncio.run(_run_from_cli(_parse_args()))
    except (ProfileBootstrapError, ValueError) as exc:
        raise SystemExit(f"PROFILE_BOOTSTRAP_FAILED: {exc}") from exc


__all__ = [
    "DEFAULT_FETCH_TIME",
    "DEFAULT_GENERATION_CONFIG",
    "DEFAULT_NOTIFICATION_TIME",
    "DEFAULT_TIMEZONE",
    "OWNER_PROFILE_SEED",
    "ProfileBootstrapError",
    "ProfileBootstrapResult",
    "bootstrap_owner_profile",
]
