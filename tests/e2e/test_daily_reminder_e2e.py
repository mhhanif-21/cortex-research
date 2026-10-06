"""E2E pengingat harian: kirim notifikasi saat ada item untriaged, cancel saat semua triaged."""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


async def _enqueue_reminder(harness, tenant_id, user_id, local_date: date):
    await seed.enqueue_job(
        harness.pool,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="daily_reminder",
        business_key=f"daily_reminder:{local_date.isoformat()}",
        payload_ref=f"postgres://daily_reminder/{local_date.isoformat()}",
    )


@pytest.mark.asyncio
async def test_reminder_sent_when_untriaged_items_remain(harness):
    """Item yang masih offered memicu notifikasi pengingat dan audit sent."""

    tenant_id, user_id = seed.new_scope()
    local_date = _today()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id)
    await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, local_date, ("2601.00041", "2601.00042")
    )

    await _enqueue_reminder(harness, tenant_id, user_id, local_date)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        reminders = await conn.fetchval(
            "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND event_type='daily_reminder'",
            tenant_id,
            user_id,
        )
        sent = await conn.fetchval(
            "SELECT count(*) FROM audit_log WHERE tenant_id=$1 AND user_id=$2 AND event_type='daily_reminder_sent'",
            tenant_id,
            user_id,
        )

    assert reminders == 1
    assert sent == 1


@pytest.mark.asyncio
async def test_reminder_cancelled_when_all_triaged(harness):
    """Tanpa item offered tersisa, pengingat dibatalkan tanpa notifikasi."""

    tenant_id, user_id = seed.new_scope()
    local_date = _today()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id)
    await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, local_date, ("2601.00043", "2601.00044")
    )
    async with harness.pool.acquire() as conn:
        await conn.execute(
            "UPDATE daily_list_items SET triage_state='accepted' WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    await _enqueue_reminder(harness, tenant_id, user_id, local_date)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        reminders = await conn.fetchval(
            "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND event_type='daily_reminder'",
            tenant_id,
            user_id,
        )
        cancelled = await conn.fetchval(
            "SELECT count(*) FROM audit_log WHERE tenant_id=$1 AND user_id=$2 AND event_type='daily_reminder_cancelled'",
            tenant_id,
            user_id,
        )

    assert reminders == 0
    assert cancelled == 1
