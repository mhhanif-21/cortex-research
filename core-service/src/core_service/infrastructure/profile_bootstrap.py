"""One-time, idempotent bootstrap for an existing Supabase Auth user.

This module deliberately does not create Auth credentials. Supabase Auth owns
the user and password lifecycle; the command only provisions the Core domain
rows after the Auth user already exists.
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


DEFAULT_RESEARCH_GOAL = (
    "Memantau perkembangan AI untuk memperluas pengetahuan, menemukan ide baru, "
    "dan mengidentifikasi metode yang dapat diterapkan pada proyek."
)
DEFAULT_TOPIC = "agentic AI"
DEFAULT_GENERATION_CATEGORY = "machine-learning"
DEFAULT_TIMEZONE = "Asia/Jakarta"
DEFAULT_FETCH_TIME = time(8, 0)
DEFAULT_NOTIFICATION_TIME = time(9, 0)
ACTIVE_TOPIC_LIMIT = 10

# User-facing order is the ranking order. The first ten slots are active under
# the current product contract; the remaining four stay persisted but inactive.
PROFILE_CATEGORIES: tuple[str, ...] = (
    "Agentic AI",
    "NLP",
    "Computer Vision",
    "Explainable AI",
    "AI Evaluation",
    "RAG",
    "Graph-RAG",
    "Machine Learning",
    "Knowledge Graphs",
    "Federated Learning",
    "Transfer Learning",
    "Fine-tuning",
    "System Design",
    "AI Safety",
)


class ProfileBootstrapError(RuntimeError):
    """Raised when an existing Auth user cannot be provisioned safely."""


@dataclass(frozen=True)
class ProfileBootstrapResult:
    user_id: UUID
    tenant_id: UUID
    category_count: int
    active_topic_count: int
    membership_created: bool
    settings_created: bool
    goal_created: bool


async def bootstrap_user_profile(
    pool: Any,
    email: str,
    *,
    display_name: str | None = None,
    goal: str = DEFAULT_RESEARCH_GOAL,
    topic: str = DEFAULT_TOPIC,
    overwrite_existing: bool = False,
) -> ProfileBootstrapResult:
    """Provision one existing Auth user without storing credentials in code.

    Re-running the command is safe. Existing settings and the active goal are
    preserved unless ``overwrite_existing`` is explicitly requested. Category
    labels are ensured as locked rows and topic slots are reconciled to the
    requested ranking.
    """

    normalized_email = email.strip()
    if not normalized_email or "@" not in normalized_email:
        raise ValueError("a valid Auth email is required")
    normalized_goal = goal.strip()
    if not normalized_goal:
        raise ValueError("goal must not be blank")
    normalized_topic = topic.strip()
    if not normalized_topic:
        raise ValueError("topic must not be blank")

    async with pool.acquire() as conn:
        async with conn.transaction():
            auth_user = await conn.fetchrow(
                """
                SELECT id
                FROM auth.users
                WHERE lower(email) = lower($1)
                ORDER BY id
                LIMIT 1
                FOR UPDATE
                """,
                normalized_email,
            )
            if auth_user is None:
                raise ProfileBootstrapError("matching Auth user not found")
            user_id = UUID(str(auth_user["id"]))

            membership = await conn.fetchrow(
                """
                SELECT tenant_id, role, status
                FROM memberships
                WHERE user_id = $1
                ORDER BY (status = 'active') DESC, created_at NULLS LAST, tenant_id
                LIMIT 1
                FOR UPDATE
                """,
                user_id,
            )
            membership_created = membership is None
            if membership is None:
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
                    user_id,
                )
            else:
                tenant_id = UUID(str(membership["tenant_id"]))
                if (
                    str(membership["role"]) != "owner"
                    or str(membership["status"]) != "active"
                ):
                    await conn.execute(
                        """
                        UPDATE memberships
                        SET role = 'owner', status = 'active', revoked_at = NULL,
                            joined_at = COALESCE(joined_at, now()), updated_at = now(),
                            version = version + 1
                        WHERE tenant_id = $1 AND user_id = $2
                        """,
                        tenant_id,
                        user_id,
                    )

            await conn.execute(
                """
                INSERT INTO profiles (user_id, display_name)
                VALUES ($1, $2)
                ON CONFLICT (user_id) DO UPDATE
                SET display_name = COALESCE(profiles.display_name, EXCLUDED.display_name),
                    updated_at = now()
                """,
                user_id,
                display_name.strip() if display_name and display_name.strip() else None,
            )

            settings = await conn.fetchrow(
                """
                SELECT id
                FROM user_settings
                WHERE tenant_id = $1 AND user_id = $2
                FOR UPDATE
                """,
                tenant_id,
                user_id,
            )
            settings_created = settings is None
            generation_config = {
                "goal": normalized_goal,
                "topic": normalized_topic,
                # Keep the legacy execution key valid for the current Worker
                # while the user-facing category taxonomy is stored below.
                "category": DEFAULT_GENERATION_CATEGORY,
                "training_help": True,
            }
            personalization_config = {"training_help": True}
            if settings is None:
                await conn.execute(
                    """
                    INSERT INTO user_settings
                        (id, tenant_id, user_id, timezone, fetch_time,
                         notification_time, generation_config,
                         personalization_config, version)
                    VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8::jsonb, 1)
                    """,
                    uuid4(),
                    tenant_id,
                    user_id,
                    DEFAULT_TIMEZONE,
                    DEFAULT_FETCH_TIME,
                    DEFAULT_NOTIFICATION_TIME,
                    json.dumps(generation_config),
                    json.dumps(personalization_config),
                )
            elif overwrite_existing:
                await conn.execute(
                    """
                    UPDATE user_settings
                    SET timezone = $1,
                        fetch_time = $2,
                        notification_time = $3,
                        generation_config = $4::jsonb,
                        personalization_config = $5::jsonb,
                        updated_at = now(),
                        version = version + 1
                    WHERE tenant_id = $6 AND user_id = $7
                    """,
                    DEFAULT_TIMEZONE,
                    DEFAULT_FETCH_TIME,
                    DEFAULT_NOTIFICATION_TIME,
                    json.dumps(generation_config),
                    json.dumps(personalization_config),
                    tenant_id,
                    user_id,
                )

            active_goal = await conn.fetchrow(
                """
                SELECT id, goal_text
                FROM research_goals
                WHERE user_id = $1 AND effective_to IS NULL
                ORDER BY effective_from DESC, id
                LIMIT 1
                FOR UPDATE
                """,
                user_id,
            )
            goal_created = active_goal is None
            if active_goal is None:
                await conn.execute(
                    """
                    INSERT INTO research_goals
                        (id, tenant_id, user_id, goal_text, effective_from,
                         created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, now(), now(), now(), 1)
                    """,
                    uuid4(),
                    tenant_id,
                    user_id,
                    normalized_goal,
                )
            elif overwrite_existing and str(active_goal["goal_text"]) != normalized_goal:
                await conn.execute(
                    """
                    UPDATE research_goals
                    SET effective_to = now(), updated_at = now(), version = version + 1
                    WHERE id = $1
                    """,
                    active_goal["id"],
                )
                await conn.execute(
                    """
                    INSERT INTO research_goals
                        (id, tenant_id, user_id, goal_text, effective_from,
                         created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, now(), now(), now(), 1)
                    """,
                    uuid4(),
                    tenant_id,
                    user_id,
                    normalized_goal,
                )
                goal_created = True

            category_ids: list[UUID] = []
            categories_created = 0
            for name in PROFILE_CATEGORIES:
                category = await conn.fetchrow(
                    """
                    SELECT id
                    FROM categories
                    WHERE user_id = $1
                      AND lower(name) = lower($2)
                      AND archived_at IS NULL
                    ORDER BY id
                    LIMIT 1
                    FOR UPDATE
                    """,
                    user_id,
                    name,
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
                        user_id,
                        name,
                    )
                    categories_created += 1
                else:
                    category_id = UUID(str(category["id"]))
                    await conn.execute(
                        """
                        UPDATE categories
                        SET tenant_id = $1, is_locked = true, archived_at = NULL,
                            updated_at = now(), version = version + 1
                        WHERE id = $2
                        """,
                        tenant_id,
                        category_id,
                    )
                category_ids.append(category_id)

            await conn.execute(
                """
                UPDATE topic_slots
                SET is_active = false, updated_at = now(), version = version + 1
                WHERE user_id = $1 AND is_active = true
                """,
                user_id,
            )

            active_topic_count = 0
            for rank, category_id in enumerate(category_ids, start=1):
                is_active = rank <= ACTIVE_TOPIC_LIMIT
                slot = await conn.fetchrow(
                    """
                    SELECT id
                    FROM topic_slots
                    WHERE user_id = $1 AND category_id = $2
                    ORDER BY created_at NULLS LAST, id
                    LIMIT 1
                    FOR UPDATE
                    """,
                    user_id,
                    category_id,
                )
                if slot is None:
                    await conn.execute(
                        """
                        INSERT INTO topic_slots
                            (id, tenant_id, user_id, category_id, rank,
                             is_active, created_at, updated_at, version)
                        VALUES ($1, $2, $3, $4, $5, $6, now(), now(), 1)
                        """,
                        uuid4(),
                        tenant_id,
                        user_id,
                        category_id,
                        rank,
                        is_active,
                    )
                else:
                    await conn.execute(
                        """
                        UPDATE topic_slots
                        SET tenant_id = $1, rank = $2, is_active = $3,
                            updated_at = now(), version = version + 1
                        WHERE id = $4
                        """,
                        tenant_id,
                        rank,
                        is_active,
                        slot["id"],
                    )
                if is_active:
                    active_topic_count += 1

            return ProfileBootstrapResult(
                user_id=user_id,
                tenant_id=tenant_id,
                category_count=len(category_ids),
                active_topic_count=active_topic_count,
                membership_created=membership_created,
                settings_created=settings_created,
                goal_created=goal_created,
            )


async def _run_from_cli(args: argparse.Namespace) -> None:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ProfileBootstrapError("DATABASE_URL is required")
    pool = await asyncpg.create_pool(database_url, min_size=1, max_size=2)
    try:
        result = await bootstrap_user_profile(
            pool,
            args.email,
            display_name=args.display_name,
            goal=args.goal,
            topic=args.topic,
            overwrite_existing=args.overwrite_existing,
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
    parser = argparse.ArgumentParser(
        description="Bootstrap Core profile rows for an existing Supabase Auth user."
    )
    parser.add_argument("--email", required=True, help="Existing Supabase Auth email")
    parser.add_argument("--display-name")
    parser.add_argument("--goal", default=DEFAULT_RESEARCH_GOAL)
    parser.add_argument("--topic", default=DEFAULT_TOPIC)
    parser.add_argument(
        "--overwrite-existing",
        action="store_true",
        help="Replace existing settings and active goal; omitted by default for safety",
    )
    return parser.parse_args()


if __name__ == "__main__":
    try:
        asyncio.run(_run_from_cli(_parse_args()))
    except (ProfileBootstrapError, ValueError) as exc:
        raise SystemExit(f"PROFILE_BOOTSTRAP_FAILED: {exc}") from exc


__all__ = [
    "ACTIVE_TOPIC_LIMIT",
    "DEFAULT_RESEARCH_GOAL",
    "PROFILE_CATEGORIES",
    "ProfileBootstrapError",
    "ProfileBootstrapResult",
    "bootstrap_user_profile",
]
