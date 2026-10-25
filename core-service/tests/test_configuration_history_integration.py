"""Regresi histori goal dan kategori melalui repository PostgreSQL produksi."""

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from core_service.infrastructure.configuration_runtime import AsyncpgConfigurationRepository
from tests.test_configuration_runtime_integration import pool


@pytest.mark.asyncio
async def test_goal_history_versions_noop_and_owner_scope(pool):
    """Menjaga satu goal aktif, waktu arsip, versi, no-op dan pemisahan pemilik."""
    tenant, user, peer = uuid4(), uuid4(), uuid4()
    repository = AsyncpgConfigurationRepository(pool)
    first_time = datetime(2026, 10, 1, tzinfo=timezone.utc)
    second_time = first_time + timedelta(days=1)
    first = await repository.replace_goal(str(tenant), str(user), " First goal ", first_time)
    assert await repository.replace_goal(str(tenant), str(user), "First goal", second_time) == first
    unchanged = await pool.fetchrow("SELECT * FROM research_goals WHERE id=$1", UUID(first))
    assert unchanged["version"] == 1
    assert unchanged["effective_from"] == first_time
    assert unchanged["effective_to"] is None
    second = await repository.replace_goal(str(tenant), str(user), "Second goal", second_time)
    await repository.replace_goal(str(tenant), str(peer), "Peer goal", second_time)
    rows = await pool.fetch(
        "SELECT * FROM research_goals WHERE tenant_id=$1 AND user_id=$2 ORDER BY version", tenant, user,
    )
    assert [str(row["id"]) for row in rows] == [first, second]
    assert [row["version"] for row in rows] == [1, 2]
    assert rows[0]["effective_to"] == rows[0]["updated_at"] == second_time
    assert rows[1]["effective_from"] == second_time
    assert rows[1]["effective_to"] is None
    assert (await repository.get_configuration(str(tenant), str(user)))["current_goal"] == "Second goal"
    assert (await repository.get_configuration(str(tenant), str(peer)))["current_goal"] == "Peer goal"


@pytest.mark.asyncio
async def test_category_lock_archive_and_historical_identity_are_owner_scoped(pool):
    """Mempertahankan identitas kategori lama dan menolak pemilihan kategori arsip/asing."""
    tenant, user, peer = uuid4(), uuid4(), uuid4()
    repository = AsyncpgConfigurationRepository(pool)
    category = await repository.create_category(str(tenant), str(user), " AI ", "Research")
    assert category["name"] == "AI"
    assert not category["archived"] and not category["is_locked"]
    with pytest.raises(ValueError, match="already exists"):
        await repository.create_category(str(tenant), str(user), "ai", None)
    with pytest.raises(LookupError, match="unavailable"):
        await repository.set_category_state(str(tenant), str(peer), category["id"], locked=True)
    await repository.set_category_state(str(tenant), str(user), category["id"], locked=True)
    await repository.replace_topics(str(tenant), str(user), [category["id"]])
    locked = (await repository.get_configuration(str(tenant), str(user)))["categories"][0]
    assert locked["is_locked"] and not locked["archived"]
    await repository.set_category_state(str(tenant), str(user), category["id"], archived=True)
    with pytest.raises(ValueError, match="unavailable"):
        await repository.replace_topics(str(tenant), str(user), [category["id"]])
    replacement = await repository.create_category(str(tenant), str(user), "AI", None)
    assert replacement["id"] != category["id"]
    history = (await repository.get_configuration(str(tenant), str(user)))["categories"]
    archived = next(item for item in history if item["id"] == category["id"])
    assert archived["archived"] and archived["name"] == "AI"
    assert await pool.fetchval("SELECT archived_at IS NOT NULL FROM categories WHERE id=$1", UUID(category["id"]))
    assert (await repository.get_configuration(str(tenant), str(peer)))["categories"] == []
