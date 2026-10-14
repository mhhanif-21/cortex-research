"""PostgreSQL integration coverage for the owner-profile bootstrap."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest
import pytest_asyncio

from contracts.api.v1.owner_profile import (
    OWNER_CATEGORY_NAMES,
    OWNER_RESEARCH_GOAL,
)
from core_service.infrastructure.profile_bootstrap import (
    DEFAULT_GENERATION_CONFIG,
    DEFAULT_TIMEZONE,
    ProfileBootstrapError,
    bootstrap_owner_profile,
)


@pytest_asyncio.fixture
async def database_pool() -> AsyncIterator[asyncpg.Pool]:
    """Provide a migrated ephemeral PostgreSQL pool; no in-memory adapter is used."""

    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], min_size=1, max_size=2,
        server_settings=TEST_DATABASE_SERVER_SETTINGS,
    )
    try:
        await pool.execute(
            """
            TRUNCATE TABLE topic_slots, categories, research_goals, user_settings,
                           profiles, memberships, auth.users
            RESTART IDENTITY CASCADE
            """
        )
        yield pool
    finally:
        await pool.close()


async def _create_auth_user(pool: asyncpg.Pool, user_id: UUID) -> None:
    """Create synthetic Auth state only inside the isolated PostgreSQL test database."""

    await pool.execute(
        "INSERT INTO auth.users (id, email) VALUES ($1, $2)",
        user_id,
        f"{user_id}@example.test",
    )


@pytest.mark.asyncio
async def test_first_and_repeat_run_keep_one_exact_owner_seed(
    database_pool: asyncpg.Pool,
) -> None:
    owner_user_id = uuid4()
    await _create_auth_user(database_pool, owner_user_id)

    first = await bootstrap_owner_profile(
        database_pool,
        owner_user_id,
        authorized_owner_user_id=owner_user_id,
    )
    before_repeat = await database_pool.fetch(
        "SELECT id, category_id, rank, is_active, version FROM topic_slots WHERE user_id = $1 ORDER BY rank",
        owner_user_id,
    )
    second = await bootstrap_owner_profile(
        database_pool,
        owner_user_id,
        authorized_owner_user_id=owner_user_id,
    )
    after_repeat = await database_pool.fetch(
        "SELECT id, category_id, rank, is_active, version FROM topic_slots WHERE user_id = $1 ORDER BY rank",
        owner_user_id,
    )

    assert first.membership_created is True
    assert second.membership_created is False
    assert first.category_count == 14
    assert first.active_topic_count == 10
    assert before_repeat == after_repeat
    assert await database_pool.fetchval("SELECT count(*) FROM memberships WHERE user_id = $1", owner_user_id) == 1
    assert await database_pool.fetchval("SELECT count(*) FROM categories WHERE user_id = $1", owner_user_id) == 14
    assert await database_pool.fetchval("SELECT count(*) FROM topic_slots WHERE user_id = $1 AND is_active", owner_user_id) == 10
    ordered_categories = await database_pool.fetch(
        """
        SELECT categories.name, categories.is_locked, topic_slots.rank, topic_slots.is_active
        FROM topic_slots
        JOIN categories ON categories.id = topic_slots.category_id
        WHERE topic_slots.user_id = $1
        ORDER BY topic_slots.rank
        """,
        owner_user_id,
    )
    assert tuple(row["name"] for row in ordered_categories) == OWNER_CATEGORY_NAMES
    assert all(bool(row["is_locked"]) for row in ordered_categories)
    assert [row["rank"] for row in ordered_categories] == list(range(1, 15))
    assert [bool(row["is_active"]) for row in ordered_categories] == [True] * 10 + [False] * 4
    assert await database_pool.fetchval(
        "SELECT goal_text FROM research_goals WHERE user_id = $1 AND effective_to IS NULL",
        owner_user_id,
    ) == OWNER_RESEARCH_GOAL
    assert await database_pool.fetchval(
        "SELECT timezone FROM user_settings WHERE user_id = $1", owner_user_id
    ) == DEFAULT_TIMEZONE


@pytest.mark.asyncio
async def test_partial_owner_rows_are_reconciled_without_duplicates(
    database_pool: asyncpg.Pool,
) -> None:
    owner_user_id = uuid4()
    tenant_id = uuid4()
    category_id = uuid4()
    await _create_auth_user(database_pool, owner_user_id)
    await database_pool.execute(
        """
        INSERT INTO memberships (id, tenant_id, user_id, role, status, joined_at)
        VALUES ($1, $2, $3, 'owner', 'active', now())
        """,
        uuid4(), tenant_id, owner_user_id,
    )
    await database_pool.execute(
        "INSERT INTO profiles (user_id, display_name) VALUES ($1, 'existing')",
        owner_user_id,
    )
    await database_pool.execute(
        """
        INSERT INTO categories (id, tenant_id, user_id, name, is_locked)
        VALUES ($1, $2, $3, $4, false)
        """,
        category_id, tenant_id, owner_user_id, OWNER_CATEGORY_NAMES[0],
    )

    result = await bootstrap_owner_profile(
        database_pool,
        owner_user_id,
        authorized_owner_user_id=owner_user_id,
    )

    assert result.membership_created is False
    assert await database_pool.fetchval("SELECT count(*) FROM profiles WHERE user_id = $1", owner_user_id) == 1
    assert await database_pool.fetchval("SELECT count(*) FROM categories WHERE user_id = $1", owner_user_id) == 14
    assert await database_pool.fetchval("SELECT is_locked FROM categories WHERE id = $1", category_id) is True


@pytest.mark.asyncio
async def test_existing_null_generation_config_is_repaired_without_overwriting_settings(
    database_pool: asyncpg.Pool,
) -> None:
    owner_user_id = uuid4()
    tenant_id = uuid4()
    await _create_auth_user(database_pool, owner_user_id)
    await database_pool.execute(
        """
        INSERT INTO memberships (id, tenant_id, user_id, role, status, joined_at)
        VALUES ($1, $2, $3, 'owner', 'active', now())
        """,
        uuid4(), tenant_id, owner_user_id,
    )
    await database_pool.execute(
        """
        INSERT INTO user_settings
            (id, tenant_id, user_id, timezone, fetch_time, notification_time,
             generation_config, personalization_config, version)
        VALUES ($1, $2, $3, 'Asia/Jakarta', '08:00', '09:00', NULL, $4::jsonb, 4)
        """,
        uuid4(), tenant_id, owner_user_id, '{"training_help": true}',
    )

    await bootstrap_owner_profile(
        database_pool,
        owner_user_id,
        authorized_owner_user_id=owner_user_id,
    )

    settings = await database_pool.fetchrow(
        """
        SELECT generation_config, version
        FROM user_settings
        WHERE tenant_id = $1 AND user_id = $2
        """,
        tenant_id,
        owner_user_id,
    )
    assert json.loads(settings["generation_config"]) == DEFAULT_GENERATION_CONFIG
    assert settings["version"] == 5


@pytest.mark.asyncio
async def test_wrong_user_cannot_be_bootstrapped(
    database_pool: asyncpg.Pool,
) -> None:
    authorized_owner_user_id = uuid4()
    wrong_user_id = uuid4()
    await _create_auth_user(database_pool, authorized_owner_user_id)
    await _create_auth_user(database_pool, wrong_user_id)

    with pytest.raises(ProfileBootstrapError, match="not the configured bootstrap owner"):
        await bootstrap_owner_profile(
            database_pool,
            wrong_user_id,
            authorized_owner_user_id=authorized_owner_user_id,
        )

    assert await database_pool.fetchval("SELECT count(*) FROM memberships WHERE user_id = $1", wrong_user_id) == 0
    assert await database_pool.fetchval("SELECT count(*) FROM profiles WHERE user_id = $1", wrong_user_id) == 0


@pytest.mark.asyncio
async def test_existing_cross_tenant_membership_is_not_promoted_or_mutated(
    database_pool: asyncpg.Pool,
) -> None:
    owner_user_id = uuid4()
    tenant_id = uuid4()
    await _create_auth_user(database_pool, owner_user_id)
    await database_pool.execute(
        """
        INSERT INTO memberships (id, tenant_id, user_id, role, status)
        VALUES ($1, $2, $3, 'guest', 'pending')
        """,
        uuid4(), tenant_id, owner_user_id,
    )

    with pytest.raises(ProfileBootstrapError, match="refuses to promote"):
        await bootstrap_owner_profile(
            database_pool,
            owner_user_id,
            authorized_owner_user_id=owner_user_id,
        )

    membership = await database_pool.fetchrow(
        "SELECT tenant_id, role, status FROM memberships WHERE user_id = $1", owner_user_id
    )
    assert UUID(str(membership["tenant_id"])) == tenant_id
    assert str(membership["role"]) == "guest"
    assert str(membership["status"]) == "pending"
    assert await database_pool.fetchval("SELECT count(*) FROM profiles WHERE user_id = $1", owner_user_id) == 0
