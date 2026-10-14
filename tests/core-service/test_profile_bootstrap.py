"""Database-backed coverage for the owner profile bootstrap and settings adapter."""

from __future__ import annotations

import json
import os
from uuid import uuid4

import asyncpg
import pytest

from contracts.api.v1 import UserSettingsPatch
from contracts.api.v1.owner_profile import OWNER_CATEGORY_NAMES
from core_service.domain.settings_repository import ConflictError
from core_service.infrastructure.profile_bootstrap import (
    DEFAULT_GENERATION_CONFIG,
    DEFAULT_TIMEZONE,
    bootstrap_owner_profile,
)
from core_service.infrastructure.settings_runtime import AsyncpgSettingsRepository


@pytest.mark.asyncio
async def test_profile_bootstrap_is_idempotent_and_reconciles_ranked_topics(empty_db):
    del empty_db
    user_id = uuid4()
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings={"search_path": "cortex,pg_catalog,public"})
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO auth.users (id, email) VALUES ($1, $2)",
                user_id,
                "test@gmail.com",
            )

        first = await bootstrap_owner_profile(
            pool, user_id, authorized_owner_user_id=user_id
        )
        assert first.category_count == len(OWNER_CATEGORY_NAMES)
        assert first.active_topic_count == 10
        assert first.membership_created is True
        assert first.settings_created is True
        assert first.goal_created is True

        second = await bootstrap_owner_profile(
            pool, user_id, authorized_owner_user_id=user_id
        )
        assert second.tenant_id == first.tenant_id
        assert second.category_count == len(OWNER_CATEGORY_NAMES)
        assert second.active_topic_count == 10
        assert second.membership_created is False
        assert second.settings_created is False
        assert second.goal_created is False

        async with pool.acquire() as conn:
            categories = await conn.fetch(
                """
                SELECT c.name, s.rank, s.is_active
                FROM categories c
                JOIN topic_slots s ON s.category_id = c.id
                WHERE c.user_id = $1
                ORDER BY s.rank
                """,
                user_id,
            )
            settings = await conn.fetchrow(
                """
                SELECT timezone, fetch_time, notification_time, generation_config
                FROM user_settings
                WHERE user_id = $1
                """,
                user_id,
            )
        assert [row["name"] for row in categories] == list(OWNER_CATEGORY_NAMES)
        assert sum(row["is_active"] for row in categories) == 10
        assert settings["timezone"] == DEFAULT_TIMEZONE
        assert str(settings["fetch_time"]) == "08:00:00"
        assert str(settings["notification_time"]) == "09:00:00"
        assert json.loads(settings["generation_config"]) == DEFAULT_GENERATION_CONFIG
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_asyncpg_settings_repository_supports_defaults_update_and_conflict(empty_db):
    del empty_db
    tenant_id, user_id = uuid4(), uuid4()
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings={"search_path": "cortex,pg_catalog,public"})
    try:
        repository = AsyncpgSettingsRepository(pool)
        defaults = await repository.get_settings(str(tenant_id), str(user_id))
        assert defaults.timezone == "Asia/Jakarta"
        assert defaults.version == 1
        assert defaults.generation_config is not None
        assert (
            defaults.generation_config["default_pipeline_version"]
            == "html_single_paper_v2"
        )

        updated = await repository.update_settings(
            str(tenant_id),
            str(user_id),
            UserSettingsPatch(
                timezone="Asia/Jakarta",
                fetch_time="07:30",
                notification_time="08:30",
                generation_config={"goal": "goal", "topic": "topic"},
                personalization_config={"training_help": False},
                base_version=1,
            ),
        )
        assert updated.fetch_time == "07:30"
        assert updated.notification_time == "08:30"
        assert updated.version == 2
        assert updated.personalization_config == {"training_help": False}

        with pytest.raises(ConflictError):
            await repository.update_settings(
                str(tenant_id),
                str(user_id),
                UserSettingsPatch(timezone="UTC", base_version=1),
            )
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_asyncpg_settings_repository_persists_report_format_default(empty_db):
    del empty_db
    tenant_id, user_id = uuid4(), uuid4()
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings={"search_path": "cortex,pg_catalog,public"})
    try:
        repository = AsyncpgSettingsRepository(pool)
        await repository.get_settings(str(tenant_id), str(user_id))

        selected = await repository.update_settings(
            str(tenant_id),
            str(user_id),
            UserSettingsPatch(
                generation_config={
                    "min_reports": 1,
                    "max_reports": 2,
                    "default_pipeline_version": "prose_summary_v1",
                },
                base_version=1,
            ),
        )
        assert selected.generation_config is not None
        assert (
            selected.generation_config["default_pipeline_version"]
            == "prose_summary_v1"
        )

        # Patch lama tanpa key format wajib mempertahankan pilihan pengguna.
        preserved = await repository.update_settings(
            str(tenant_id),
            str(user_id),
            UserSettingsPatch(
                generation_config={"min_reports": 1, "max_reports": 3},
                base_version=2,
            ),
        )
        assert preserved.generation_config is not None
        assert (
            preserved.generation_config["default_pipeline_version"]
            == "prose_summary_v1"
        )

        with pytest.raises(ValueError):
            await repository.update_settings(
                str(tenant_id),
                str(user_id),
                UserSettingsPatch(
                    generation_config={"default_pipeline_version": "unknown_v9"},
                    base_version=3,
                ),
            )
    finally:
        await pool.close()
