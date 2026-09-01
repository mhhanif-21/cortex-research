"""Idempotently seed the approved owner profile for an existing Auth UUID.

This is an operator-only command. It never creates credentials and rejects a
target that is not the explicitly configured owner UUID or that already has an
unsafe membership shape. The database transaction is intentionally narrow so
that a failed validation rolls back every domain-row change.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from dataclasses import dataclass
from datetime import time
from typing import Any
from uuid import UUID, uuid4

import asyncpg

from contracts.api.v1.f134 import JAKARTA_TIMEZONE, OwnerProfileSeedManifest


# The F134 contract validates the owner-approved goal, category order, and
# active ranks in one non-secret declaration. This module must not duplicate
# that business data or contain an owner email/password.
OWNER_PROFILE_SEED = OwnerProfileSeedManifest()
DEFAULT_TIMEZONE = JAKARTA_TIMEZONE
DEFAULT_FETCH_TIME = time(8, 0)
DEFAULT_NOTIFICATION_TIME = time(9, 0)
DEFAULT_GENERATION_CONFIG = {"min_reports": 1, "max_reports": 4}
DEFAULT_PERSONALIZATION_CONFIG = {"training_help": True}


class ProfileBootstrapError(RuntimeError):
    """Raised when the owner seed cannot be applied without broad mutation."""


@dataclass(frozen=True)
class ProfileBootstrapResult:
    """Safe, non-identifying summary emitted by a successful bootstrap."""

    tenant_id: UUID
    category_count: int
    active_topic_count: int
    membership_created: bool
    settings_created: bool
    goal_created: bool


def _required_uuid(value: str, setting_name: str) -> UUID:
    """Parse a required non-secret UUID configuration value without logging it."""

    try:
        return UUID(value.strip())
    except (AttributeError, ValueError) as exc:
        raise ProfileBootstrapError(f"{setting_name} must be a UUID") from exc


async def _resolve_owner_membership(conn: Any, owner_user_id: UUID) -> tuple[UUID, bool]:
    """Return one active owner membership or create it when no membership exists.

    Existing guest, revoked, pending, or multiple memberships are deliberately
    rejected rather than promoted. That prevents this one-time command from
    changing another tenant relationship.
    """

    memberships = await conn.fetch(
        """
        SELECT tenant_id, role, status
        FROM memberships
        WHERE user_id = $1
        ORDER BY tenant_id
        FOR UPDATE
        """,
        owner_user_id,
    )
    if not memberships:
        tenant_id = uuid4()
        await conn.execute(
            """
            INSERT INTO memberships
                (id, tenant_id, user_id, role, status, joined_at,
                 created_at, updated_at, version)
            VALUES ($1, $2, $3, 'owner', 'active', now(), now(), now(), 1)
            """,
            uuid4(),
            tenant_id,
            owner_user_id,
        )
        return tenant_id, True

    if len(memberships) != 1:
        raise ProfileBootstrapError("owner bootstrap requires exactly one membership")
    membership = memberships[0]
    if str(membership["role"]) != "owner" or str(membership["status"]) != "active":
        raise ProfileBootstrapError("owner bootstrap refuses to promote an existing membership")
    return UUID(str(membership["tenant_id"])), False


async def _ensure_profile(conn: Any, owner_user_id: UUID, display_name: str | None) -> None:
    """Create the Auth-linked profile once without overwriting an existing name."""

    await conn.execute(
        """
        INSERT INTO profiles (user_id, display_name)
        VALUES ($1, $2)
        ON CONFLICT (user_id) DO NOTHING
        """,
        owner_user_id,
        display_name.strip() if display_name and display_name.strip() else None,
    )


async def _ensure_settings(conn: Any, tenant_id: UUID, owner_user_id: UUID) -> bool:
    """Create Jakarta defaults once and reject a mismatched tenant/settings row."""

    inserted = await conn.fetchval(
        """
        INSERT INTO user_settings
            (id, tenant_id, user_id, timezone, fetch_time, notification_time,
             generation_config, personalization_config, version)
        VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8::jsonb, 1)
        ON CONFLICT (tenant_id, user_id) DO NOTHING
        RETURNING id
        """,
        uuid4(),
        tenant_id,
        owner_user_id,
        DEFAULT_TIMEZONE,
        DEFAULT_FETCH_TIME,
        DEFAULT_NOTIFICATION_TIME,
        json.dumps(DEFAULT_GENERATION_CONFIG),
        json.dumps(DEFAULT_PERSONALIZATION_CONFIG),
    )
    settings_rows = await conn.fetch(
        """
        SELECT tenant_id, timezone, fetch_time, notification_time, generation_config
        FROM user_settings
        WHERE user_id = $1
        FOR UPDATE
        """,
        owner_user_id,
    )
    if len(settings_rows) != 1:
        raise ProfileBootstrapError("owner bootstrap requires exactly one settings row")
    settings = settings_rows[0]
    if (
        UUID(str(settings["tenant_id"])) != tenant_id
        or str(settings["timezone"]) != DEFAULT_TIMEZONE
        or settings["fetch_time"] != DEFAULT_FETCH_TIME
        or settings["notification_time"] != DEFAULT_NOTIFICATION_TIME
    ):
        raise ProfileBootstrapError("existing settings do not match the approved owner seed")
    if settings["generation_config"] is None:
        await conn.execute(
            """
            UPDATE user_settings
            SET generation_config = $1::jsonb, updated_at = now(), version = version + 1
            WHERE tenant_id = $2 AND user_id = $3 AND generation_config IS NULL
            """,
            json.dumps(DEFAULT_GENERATION_CONFIG),
            tenant_id,
            owner_user_id,
        )
    return inserted is not None


async def _ensure_goal(conn: Any, tenant_id: UUID, owner_user_id: UUID) -> bool:
    """Create exactly one active approved goal and never rewrite a prior goal."""

    goals = await conn.fetch(
        """
        SELECT id, tenant_id, goal_text
        FROM research_goals
        WHERE user_id = $1 AND effective_to IS NULL
        ORDER BY effective_from DESC, id
        FOR UPDATE
        """,
        owner_user_id,
    )
    if not goals:
        await conn.execute(
            """
            INSERT INTO research_goals
                (id, tenant_id, user_id, goal_text, effective_from,
                 created_at, updated_at, version)
            VALUES ($1, $2, $3, $4, now(), now(), now(), 1)
            """,
            uuid4(),
            tenant_id,
            owner_user_id,
            OWNER_PROFILE_SEED.research_goal,
        )
        return True
    if len(goals) != 1:
        raise ProfileBootstrapError("owner bootstrap requires exactly one active goal")
    goal = goals[0]
    if (
        UUID(str(goal["tenant_id"])) != tenant_id
        or str(goal["goal_text"]) != OWNER_PROFILE_SEED.research_goal
    ):
        raise ProfileBootstrapError("existing active goal does not match the approved owner seed")
    return False


async def _ensure_categories(
    conn: Any, tenant_id: UUID, owner_user_id: UUID
) -> tuple[UUID, ...]:
    """Return approved category IDs in manifest order, locking only owner rows."""

    category_ids: list[UUID] = []
    for category_name in OWNER_PROFILE_SEED.categories:
        category = await conn.fetchrow(
            """
            SELECT id, tenant_id, is_locked
            FROM categories
            WHERE user_id = $1
              AND lower(name) = lower($2)
              AND archived_at IS NULL
            ORDER BY id
            LIMIT 1
            FOR UPDATE
            """,
            owner_user_id,
            category_name,
        )
        if category is None:
            category_id = uuid4()
            await conn.execute(
                """
                INSERT INTO categories
                    (id, tenant_id, user_id, name, is_locked,
                     created_at, updated_at, version)
                VALUES ($1, $2, $3, $4, true, now(), now(), 1)
                """,
                category_id,
                tenant_id,
                owner_user_id,
                category_name,
            )
        else:
            category_id = UUID(str(category["id"]))
            if UUID(str(category["tenant_id"])) != tenant_id:
                raise ProfileBootstrapError("category tenant does not match owner membership")
            if not bool(category["is_locked"]):
                await conn.execute(
                    """
                    UPDATE categories
                    SET is_locked = true, updated_at = now(), version = version + 1
                    WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                    """,
                    category_id,
                    tenant_id,
                    owner_user_id,
                )
        category_ids.append(category_id)
    return tuple(category_ids)


async def _ensure_topic_slots(
    conn: Any,
    tenant_id: UUID,
    owner_user_id: UUID,
    category_ids: tuple[UUID, ...],
) -> None:
    """Reconcile ranked seed slots without rank drift on a repeat execution."""

    slots = await conn.fetch(
        """
        SELECT id, tenant_id, category_id, rank, is_active
        FROM topic_slots
        WHERE user_id = $1
        ORDER BY id
        FOR UPDATE
        """,
        owner_user_id,
    )
    slots_by_category: dict[UUID, list[Any]] = {}
    for slot in slots:
        if UUID(str(slot["tenant_id"])) != tenant_id:
            raise ProfileBootstrapError("topic slot tenant does not match owner membership")
        category_id = UUID(str(slot["category_id"]))
        slots_by_category.setdefault(category_id, []).append(slot)

    expected_active_ranks = set(OWNER_PROFILE_SEED.active_topic_slots)
    seeded_category_ids = set(category_ids)
    layout_matches = True
    for rank, category_id in enumerate(category_ids, start=1):
        category_slots = slots_by_category.get(category_id, [])
        if len(category_slots) != 1:
            layout_matches = False
            continue
        slot = category_slots[0]
        if int(slot["rank"]) != rank or bool(slot["is_active"]) != (rank in expected_active_ranks):
            layout_matches = False
    if any(
        bool(slot["is_active"]) and UUID(str(slot["category_id"])) not in seeded_category_ids
        for slot in slots
    ):
        layout_matches = False
    if layout_matches:
        return

    # Temporarily disable active ranks before moving rows, avoiding collisions
    # with the partial unique active-rank index during a reorder.
    await conn.execute(
        """
        UPDATE topic_slots
        SET is_active = false, updated_at = now(), version = version + 1
        WHERE user_id = $1 AND is_active = true
        """,
        owner_user_id,
    )
    for rank, category_id in enumerate(category_ids, start=1):
        category_slots = slots_by_category.get(category_id, [])
        if len(category_slots) > 1:
            raise ProfileBootstrapError("owner bootstrap refuses duplicate category topic slots")
        is_active = rank in expected_active_ranks
        if not category_slots:
            await conn.execute(
                """
                INSERT INTO topic_slots
                    (id, tenant_id, user_id, category_id, rank,
                     is_active, created_at, updated_at, version)
                VALUES ($1, $2, $3, $4, $5, $6, now(), now(), 1)
                """,
                uuid4(),
                tenant_id,
                owner_user_id,
                category_id,
                rank,
                is_active,
            )
        else:
            await conn.execute(
                """
                UPDATE topic_slots
                SET rank = $1, is_active = $2, updated_at = now(), version = version + 1
                WHERE id = $3 AND tenant_id = $4 AND user_id = $5
                """,
                rank,
                is_active,
                category_slots[0]["id"],
                tenant_id,
                owner_user_id,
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
