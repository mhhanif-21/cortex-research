"""Idempotent seed primitives for the approved owner profile.

The seed declaration lives in the versioned contract; this module reconciles the
database rows without duplicating business data or creating credentials.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import time
from typing import Any
from uuid import UUID, uuid4

from contracts.api.v1.base import JAKARTA_TIMEZONE
from contracts.api.v1.owner_profile import OwnerProfileSeedManifest
from contracts.report_formats import PIPELINE_VERSION_SOURCE_READTHROUGH


# Kontrak memvalidasi goal, urutan kategori, dan slot aktif dalam satu deklarasi
# non-rahasia. Modul ini dilarang menduplikasi data bisnis tersebut.
OWNER_PROFILE_SEED = OwnerProfileSeedManifest()
DEFAULT_TIMEZONE = JAKARTA_TIMEZONE
DEFAULT_FETCH_TIME = time(8, 0)
DEFAULT_NOTIFICATION_TIME = time(9, 0)
DEFAULT_GENERATION_CONFIG = {
    "min_reports": 1,
    "max_reports": 4,
    "default_pipeline_version": PIPELINE_VERSION_SOURCE_READTHROUGH,
}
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

    # Nonaktifkan rank aktif lebih dulu untuk menghindari bentrok indeks unik
    # saat baris dipindahkan pada proses reorder.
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
