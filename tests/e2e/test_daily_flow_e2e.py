"""E2E alur harian: daily_fetch, rank_candidates, publikasi daftar, dan notifikasi."""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")


def _today() -> str:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date().isoformat()


def _today_date() -> date:
    return date.fromisoformat(_today())


async def _enqueue_daily_fetch(harness, tenant_id, user_id, local_date: str):
    await seed.enqueue_job(
        harness.pool,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="daily_fetch",
        business_key=f"daily_fetch:{local_date}",
        payload_ref=f"postgres://daily_fetch/{local_date}",
    )


@pytest.mark.asyncio
async def test_daily_fetch_rank_publish_notifies_and_lists(harness):
    """Satu slot menghasilkan daftar aktif, item tawaran, dan notifikasi siap."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id, fetch_time="06:00")
    await seed.seed_daily_slots(harness.pool, tenant_id, user_id, names=("Machine Learning",))
    harness.discovery_adapter.candidates_per_search = 2
    local_date = _today()

    await _enqueue_daily_fetch(harness, tenant_id, user_id, local_date)
    processed = await harness.drain()
    assert processed >= 3

    async with harness.pool.acquire() as conn:
        daily_list = await conn.fetchrow(
            "SELECT id, status FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
            tenant_id,
            user_id,
            _today_date(),
        )
        items = await conn.fetchval(
            "SELECT count(*) FROM daily_list_items WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        offered = await conn.fetchval(
            "SELECT count(*) FROM papers WHERE tenant_id=$1 AND user_id=$2 AND status='offered'",
            tenant_id,
            user_id,
        )
        translated = await conn.fetchval(
            "SELECT count(*) FROM papers WHERE tenant_id=$1 AND user_id=$2 AND abstract_id IS NOT NULL",
            tenant_id,
            user_id,
        )
        notif = await conn.fetchval(
            "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND event_type='daily_list_ready'",
            tenant_id,
            user_id,
        )
        run_status = await conn.fetchval(
            "SELECT status FROM daily_discovery_runs WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    assert daily_list is not None and daily_list["status"] == "active"
    assert items == 2 and offered == 2
    assert translated == 2
    assert notif == 1
    assert run_status == "ranked"

    read = await harness.core.get(
        f"/v1/daily-lists/{local_date}", headers=harness.auth_headers(user_id)
    )
    assert read.status_code == 200, read.text
    payload = read.json()
    assert payload["status"].casefold() == "active"
    assert len(payload["items"]) == 2
    assert all(item["status"].casefold() == "offered" for item in payload["items"])


@pytest.mark.asyncio
async def test_daily_fetch_without_candidates_publishes_empty_success(harness):
    """Tanpa kandidat, daftar ditandai empty_success tanpa item atau notifikasi."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id, fetch_time="06:00")
    await seed.seed_daily_slots(harness.pool, tenant_id, user_id, names=("Machine Learning",))
    harness.discovery_adapter.candidates_per_search = 0
    local_date = _today()

    await _enqueue_daily_fetch(harness, tenant_id, user_id, local_date)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        status = await conn.fetchval(
            "SELECT status FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
            tenant_id,
            user_id,
            _today_date(),
        )
        items = await conn.fetchval(
            "SELECT count(*) FROM daily_list_items WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        notif = await conn.fetchval(
            "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    assert status == "empty_success"
    assert items == 0
    assert notif == 0
