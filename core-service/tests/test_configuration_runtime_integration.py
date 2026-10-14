from datetime import date
from uuid import UUID, uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import json
import os
import pytest
import pytest_asyncio

from contracts.api.v1 import UserSettingsPatch
from core_service.infrastructure.configuration_runtime import (
    AsyncpgConfigurationRepository,
    ConfigurationConflictError,
)
from core_service.infrastructure.profile_seed import DEFAULT_PERSONALIZATION_CONFIG
from core_service.infrastructure.settings_runtime import AsyncpgSettingsRepository


@pytest_asyncio.fixture
async def pool():
    database_pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await database_pool.execute(
            "TRUNCATE audit_log, job_queue, topic_plan_items, topic_plans, topic_slots, categories, "
            "research_goals, user_settings RESTART IDENTITY CASCADE"
        )
        yield database_pool
    finally:
        await database_pool.close()


@pytest.mark.asyncio
async def test_configuration_preserves_base_ranks_and_effectively_replaces_them(pool):
    tenant, user = uuid4(), uuid4()
    repository = AsyncpgConfigurationRepository(pool)
    categories = []
    for index in range(11):
        category = uuid4()
        categories.append(str(category))
        await pool.execute(
            "INSERT INTO categories(id,tenant_id,user_id,name) VALUES($1,$2,$3,$4)",
            category, tenant, user, str(index),
        )

    await repository.replace_topics(str(tenant), str(user), categories)
    await repository.pin(str(tenant), str(user), categories[10])
    active = await pool.fetch(
        "SELECT rank, temporary_pin FROM topic_slots WHERE tenant_id=$1 AND user_id=$2 "
        "AND is_active ORDER BY rank", tenant, user,
    )
    assert len(active) == 10
    assert [row["rank"] for row in active] == list(range(1, 10)) + [11]
    assert active[-1]["temporary_pin"] is True

    plan_id = await repository.create_plan(
        str(tenant), str(user), date(2026, 1, 1), date(2026, 1, 2), categories[:2],
        {"min_reports": 2, "max_reports": 3},
    )
    effective = await repository.effective_topics(str(tenant), str(user), date(2026, 1, 1))
    assert effective == {
        "source": "plan", "plan_id": plan_id, "categories": categories[:2],
        "generation_config": {"min_reports": 2, "max_reports": 3},
    }
    after_expiry = await repository.effective_topics(str(tenant), str(user), date(2026, 1, 3))
    assert after_expiry["source"] == "default"
    assert after_expiry["categories"][-1] == categories[10]
    assert after_expiry["generation_config"] == {"min_reports": 1, "max_reports": 4}


@pytest.mark.asyncio
async def test_goal_category_bounds_and_plan_conflicts_are_persistent(pool):
    tenant, user = uuid4(), uuid4()
    repository = AsyncpgConfigurationRepository(pool)
    categories = []
    for index in range(2):
        category = uuid4()
        categories.append(str(category))
        await pool.execute(
            "INSERT INTO categories(id,tenant_id,user_id,name) VALUES($1,$2,$3,$4)", category, tenant, user, str(index),
        )
    first = await repository.replace_goal(str(tenant), str(user), "first goal")
    second = await repository.replace_goal(str(tenant), str(user), "second goal")
    assert first != second
    assert await pool.fetchval(
        "SELECT count(*) FROM research_goals WHERE tenant_id=$1 AND user_id=$2 AND effective_to IS NULL", tenant, user,
    ) == 1
    await repository.set_category_state(str(tenant), str(user), categories[0], locked=True, archived=True)
    row = await pool.fetchrow("SELECT is_locked, archived_at FROM categories WHERE id=$1", UUID(categories[0]))
    assert row["is_locked"] and row["archived_at"] is not None
    with pytest.raises(ValueError, match="unavailable"):
        await repository.create_plan(str(tenant), str(user), date(2026, 2, 1), date(2026, 2, 2), categories)
    await repository.set_category_state(str(tenant), str(user), categories[0], archived=False)
    await repository.create_plan(str(tenant), str(user), date(2026, 2, 1), date(2026, 2, 2), categories)
    with pytest.raises(ConfigurationConflictError, match="overlap"):
        await repository.create_plan(str(tenant), str(user), date(2026, 2, 2), date(2026, 2, 3), categories)
    for month in range(3, 9):
        await repository.create_plan(
            str(tenant), str(user), date(2026, month, 1), date(2026, month, 2), categories
        )
    with pytest.raises(ConfigurationConflictError, match="maximum 7"):
        await repository.create_plan(str(tenant), str(user), date(2026, 9, 1), date(2026, 9, 2), categories)


@pytest.mark.asyncio
async def test_three_schedule_changes_enqueue_idempotent_domain_jobs(pool):
    tenant, user = uuid4(), uuid4()
    repository = AsyncpgSettingsRepository(pool)
    updated = await repository.update_settings(
        str(tenant), str(user), UserSettingsPatch(fetch_time="07:00", notification_time="08:00", reminder_time="09:00"),
    )
    assert (updated.fetch_time, updated.notification_time, updated.reminder_time) == ("07:00", "08:00", "09:00")
    job_types = await pool.fetch(
        "SELECT job_type FROM job_queue WHERE tenant_id=$1 AND user_id=$2", tenant, user,
    )
    assert sorted(row["job_type"] for row in job_types) == [
        "daily_fetch",
        "daily_reminder",
        "inactivity_autonomous_generation",
    ]
    await repository.update_settings(str(tenant), str(user), UserSettingsPatch())
    assert await pool.fetchval(
        "SELECT count(*) FROM job_queue WHERE tenant_id=$1 AND user_id=$2", tenant, user,
    ) == 3


@pytest.mark.asyncio
async def test_f134_t18_configuration_projection_is_durable_and_owner_scoped(pool):
    tenant, user, other_user = uuid4(), uuid4(), uuid4()
    repository = AsyncpgConfigurationRepository(pool)
    category_ids = []
    for index in range(11):
        category = await repository.create_category(
            str(tenant), str(user), f"topic {index}", f"description {index}"
        )
        category_ids.append(category["id"])

    await repository.replace_goal(str(tenant), str(user), "durable research goal")
    await repository.replace_topics(str(tenant), str(user), category_ids)
    await repository.pin(str(tenant), str(user), category_ids[-1])
    plan_id = await repository.create_plan(
        str(tenant),
        str(user),
        date(2026, 3, 1),
        date(2026, 3, 2),
        category_ids[:2],
        {"min_reports": 2, "max_reports": 3},
    )
    await repository.create_category(str(tenant), str(other_user), "other user", None)

    snapshot = await repository.get_configuration(str(tenant), str(user))

    assert snapshot["current_goal"] == "durable research goal"
    assert {category["id"] for category in snapshot["categories"]} == set(category_ids)
    assert snapshot["limits"] == {
        "max_topics": 30,
        "active_topic_slots": 10,
        "max_plans": 7,
        "min_reports": 1,
        "max_reports": 4,
    }
    assert len(snapshot["topic_slots"]) == 11
    assert sum(slot["is_active"] for slot in snapshot["topic_slots"]) == 10
    pinned = next(slot for slot in snapshot["topic_slots"] if slot["category_id"] == category_ids[-1])
    assert pinned == {
        "category_id": category_ids[-1],
        "rank": 11,
        "is_active": True,
        "temporary_pin": True,
    }
    assert snapshot["plans"] == [
        {
            "id": plan_id,
            "start_date": date(2026, 3, 1),
            "end_date": date(2026, 3, 2),
            "status": "scheduled",
            "category_ids": category_ids[:2],
            "generation_config": {"min_reports": 2, "max_reports": 3},
        }
    ]


@pytest.mark.asyncio
async def test_system_catalog_selection_is_cross_domain_and_bounded(pool):
    tenant, user = uuid4(), uuid4()
    repository = AsyncpgConfigurationRepository(pool)
    subcategory_keys = ["physics-optics", "q-fin-st", "q-bio-nc", "stat-ap", "econ-em"]

    await repository.replace_selection(str(tenant), str(user), subcategory_keys)

    rows = await pool.fetch(
        """SELECT category.name, slot.rank, slot.is_active
           FROM topic_slots slot JOIN categories category ON category.id=slot.category_id
           WHERE slot.tenant_id=$1 AND slot.user_id=$2
           ORDER BY slot.rank""",
        tenant, user,
    )
    assert [row["rank"] for row in rows] == [1, 2, 3, 4, 5]
    assert all(row["is_active"] for row in rows)
    assert {row["name"] for row in rows} == {
        "Optics", "Statistical Finance", "Neurons and Cognition", "Applications", "Econometrics",
    }
    descriptions = await pool.fetch("SELECT description FROM categories WHERE tenant_id=$1 AND user_id=$2", tenant, user)
    assert all(str(row["description"]).startswith("system:") for row in descriptions)

    with pytest.raises(ValueError, match="at most 10 active subcategories"):
        await repository.replace_selection(
            str(tenant),
            str(user),
            subcategory_keys + [
                "ai", "machine-learning", "nlp", "computer-vision", "information-retrieval", "statistical-ml",
            ],
        )
    with pytest.raises(ValueError, match="unknown system subcategory"):
        await repository.replace_selection(str(tenant), str(user), ["not-a-real-subcategory"])
    with pytest.raises(ValueError, match="duplicate system subcategory"):
        await repository.replace_selection(str(tenant), str(user), ["ai", "Artificial Intelligence"])


@pytest.mark.asyncio
async def test_legacy_categories_are_migrated_or_archived_with_audit(pool):
    tenant, user = uuid4(), uuid4()
    await pool.executemany(
        "INSERT INTO categories(id,tenant_id,user_id,name) VALUES($1,$2,$3,$4)",
        [
            (uuid4(), tenant, user, "Machine Learning"),
            (uuid4(), tenant, user, "RAG"),
            (uuid4(), tenant, user, "My Random Topic"),
        ],
    )
    await pool.executemany(
        "INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank,is_active) VALUES($1,$2,$3,$4,$5,true)",
        [
            (uuid4(), tenant, user, row["id"], index)
            for index, row in enumerate(
                await pool.fetch("SELECT id FROM categories WHERE tenant_id=$1 AND user_id=$2 ORDER BY name", tenant, user),
                start=1,
            )
        ],
    )
    repository = AsyncpgConfigurationRepository(pool)

    result = await repository.migrate_legacy_categories(str(tenant), str(user))

    assert result == {"migrated": 2, "archived": 1}
    rows = {
        row["name"]: row
        for row in await pool.fetch(
            "SELECT name, description, is_locked, archived_at FROM categories WHERE tenant_id=$1 AND user_id=$2",
            tenant, user,
        )
    }
    assert rows["Machine Learning"]["archived_at"] is None
    assert rows["Machine Learning"]["is_locked"] is True
    assert rows["Information Retrieval"]["archived_at"] is None
    assert rows["Information Retrieval"]["description"] == "system:information-retrieval:cs.IR"
    assert rows["My Random Topic"]["archived_at"] is not None
    events = await pool.fetch(
        "SELECT event_type FROM audit_log WHERE tenant_id=$1 AND user_id=$2", tenant, user,
    )
    assert sorted(row["event_type"] for row in events) == [
        "category_legacy_archived",
        "category_legacy_migrated",
        "category_legacy_migrated",
    ]
    assert await pool.fetchval(
        "SELECT count(*) FROM topic_slots WHERE tenant_id=$1 AND user_id=$2 AND is_active", tenant, user,
    ) == 2


@pytest.mark.asyncio
async def test_training_help_default_false_and_report_bounds_are_validated(pool):
    assert DEFAULT_PERSONALIZATION_CONFIG == {"training_help": False}

    tenant, user = uuid4(), uuid4()
    repository = AsyncpgSettingsRepository(pool)

    fresh = await repository.get_settings(str(tenant), str(user))
    assert fresh.personalization_config == {"training_help": False}

    updated = await repository.update_settings(
        str(tenant), str(user), UserSettingsPatch(timezone="Asia/Jakarta"),
    )
    assert updated.personalization_config == {"training_help": False}
    stored = await pool.fetchval(
        "SELECT personalization_config FROM user_settings WHERE tenant_id=$1 AND user_id=$2",
        tenant, user,
    )
    assert json.loads(stored) == {"training_help": False}

    for invalid in ({"min_reports": 0}, {"max_reports": 5}, {"min_reports": 3, "max_reports": 2}):
        with pytest.raises(ValueError, match="1 <= min_reports <= max_reports <= 4"):
            await repository.update_settings(
                str(tenant), str(user), UserSettingsPatch(generation_config=invalid),
            )
    valid = await repository.update_settings(
        str(tenant),
        str(user),
        UserSettingsPatch(generation_config={"min_reports": 2, "max_reports": 3}),
    )
    assert (valid.generation_config or {}).get("min_reports") == 2
    assert (valid.generation_config or {}).get("max_reports") == 3
