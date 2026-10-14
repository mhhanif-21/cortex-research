"""E2E ambil-alih otonom: seleksi LLM saat pengguna tidak memilih paper hari itu."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


async def _enqueue_inactivity(harness, tenant_id, user_id, offer_date: date):
    scheduled = (offer_date + timedelta(days=1)).isoformat()
    await seed.enqueue_job(
        harness.pool,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="inactivity_autonomous_generation",
        business_key=f"inactivity_autonomous_generation:{scheduled}",
        payload_ref=f"postgres://inactivity_autonomous_generation/{scheduled}",
    )


async def _run_status(harness, tenant_id, user_id, offer_date: date):
    async with harness.pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT status FROM inactivity_generation_runs WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
            tenant_id,
            user_id,
            offer_date,
        )


async def _set_offer_window(harness, tenant_id, user_id, offer_date: date, *, expires_at: datetime) -> None:
    """Menyimpan jendela triase eksplisit pada daftar yang ditargetkan skenario."""
    await harness.pool.execute(
        "UPDATE daily_lists SET available_at=$4,expires_at=$5 WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
        tenant_id, user_id, offer_date, expires_at - timedelta(hours=24), expires_at,
    )


async def _expire_offer_window(harness, tenant_id, user_id, offer_date: date) -> None:
    """Menjadikan daftar tertentu kedaluwarsa tanpa mengubah fixture bersama."""
    await _set_offer_window(
        harness, tenant_id, user_id, offer_date,
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )


@pytest.mark.asyncio
async def test_zero_triage_triggers_autonomous_selection_and_summary(harness):
    """Tanpa triase, LLM memilih paper, report dibuat, dan ringkasan dikirim."""

    tenant_id, user_id = seed.new_scope()
    offer_date = _today()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool,
        tenant_id,
        user_id,
        generation_config={"min_reports": 1, "max_reports": 2},
    )
    await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, offer_date, ("2601.00001", "2601.00002")
    )
    await _expire_offer_window(harness, tenant_id, user_id, offer_date)

    await _enqueue_inactivity(harness, tenant_id, user_id, offer_date)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        selected = await conn.fetchval(
            "SELECT count(*) FROM inactivity_generation_items WHERE tenant_id=$1 AND user_id=$2 AND selected=true",
            tenant_id,
            user_id,
        )
        ready = await conn.fetchval(
            "SELECT count(*) FROM papers WHERE tenant_id=$1 AND user_id=$2 AND status='report_ready'",
            tenant_id,
            user_id,
        )
        selected_notif = await conn.fetchval(
            "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND event_type='inactivity_papers_selected'",
            tenant_id,
            user_id,
        )
        summary_notif = await conn.fetchval(
            "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND event_type='autonomous_summary_ready'",
            tenant_id,
            user_id,
        )

    assert selected == 2
    assert ready == 2
    assert selected_notif == 1
    assert summary_notif == 1
    assert await _run_status(harness, tenant_id, user_id, offer_date) == "notified"


@pytest.mark.asyncio
async def test_triage_on_offer_date_skips_only_that_paper(harness):
    """Keputusan triase hanya mengecualikan paper terkait, paper lain tetap dievaluasi."""

    tenant_id, user_id = seed.new_scope()
    offer_date = _today()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id)
    papers = await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, offer_date, ("2601.00001", "2601.00002")
    )
    await _expire_offer_window(harness, tenant_id, user_id, offer_date)
    await seed.seed_triage_decision(harness.pool, tenant_id, user_id, papers[0][0], action="accept")

    await _enqueue_inactivity(harness, tenant_id, user_id, offer_date)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        items = await conn.fetch(
            "SELECT paper_id FROM inactivity_generation_items WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        reports = await conn.fetchval(
            "SELECT count(*) FROM reports WHERE tenant_id=$1 AND user_id=$2", tenant_id, user_id
        )

    assert [row["paper_id"] for row in items] == [papers[1][0]]
    assert reports == 1
    assert await _run_status(harness, tenant_id, user_id, offer_date) == "notified"


@pytest.mark.asyncio
async def test_selection_respects_configured_quota(harness):
    """Kuota min/max membatasi jumlah paper yang dipilih otomatis."""

    tenant_id, user_id = seed.new_scope()
    offer_date = _today()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool,
        tenant_id,
        user_id,
        generation_config={"min_reports": 2, "max_reports": 2},
    )
    await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, offer_date, ("2601.00001", "2601.00002", "2601.00003")
    )
    await _expire_offer_window(harness, tenant_id, user_id, offer_date)

    await _enqueue_inactivity(harness, tenant_id, user_id, offer_date)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        selected = await conn.fetchval(
            "SELECT count(*) FROM inactivity_generation_items WHERE tenant_id=$1 AND user_id=$2 AND selected=true",
            tenant_id,
            user_id,
        )
        returned = await conn.fetchval(
            "SELECT count(*) FROM inactivity_generation_items WHERE tenant_id=$1 AND user_id=$2 AND selected=false",
            tenant_id,
            user_id,
        )

    assert selected == 2
    assert returned == 1


@pytest.mark.asyncio
async def test_cold_start_uses_goal_only_candidates(harness):
    """Daftar harian kosong menggunakan kandidat fallback setelah jendela kedaluwarsa."""

    tenant_id, user_id = seed.new_scope()
    offer_date = _today()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id)
    await seed.seed_offered_papers(harness.pool, tenant_id, user_id, offer_date, ())
    await _expire_offer_window(harness, tenant_id, user_id, offer_date)
    await seed.seed_papers(harness.pool, tenant_id, user_id, ("2601.00001", "2601.00002"))

    await _enqueue_inactivity(harness, tenant_id, user_id, offer_date)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        selected = await conn.fetchval(
            "SELECT count(*) FROM inactivity_generation_items WHERE tenant_id=$1 AND user_id=$2 AND selected=true",
            tenant_id,
            user_id,
        )

    assert selected == 2
    assert await _run_status(harness, tenant_id, user_id, offer_date) == "notified"


@pytest.mark.asyncio
async def test_no_candidates_marks_run_empty(harness):
    """Tanpa kandidat sama sekali, run ditandai empty tanpa report."""

    tenant_id, user_id = seed.new_scope()
    offer_date = _today()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id)
    await seed.seed_offered_papers(harness.pool, tenant_id, user_id, offer_date, ())
    await _expire_offer_window(harness, tenant_id, user_id, offer_date)

    await _enqueue_inactivity(harness, tenant_id, user_id, offer_date)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        items = await conn.fetchval(
            "SELECT count(*) FROM inactivity_generation_items WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    assert await _run_status(harness, tenant_id, user_id, offer_date) == "empty"
    assert items == 0


@pytest.mark.asyncio
async def test_early_takeover_waits_until_persisted_deadline(harness):
    """Job dini tidak memanggil selector dan dijadwalkan ulang tepat pada deadline daftar."""
    tenant_id, user_id = seed.new_scope()
    offer_date = _today()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id)
    await seed.seed_offered_papers(harness.pool, tenant_id, user_id, offer_date)
    deadline = datetime.now(timezone.utc) + timedelta(hours=2)
    await _set_offer_window(harness, tenant_id, user_id, offer_date, expires_at=deadline)
    harness.inactivity_selector.select = AsyncMock(wraps=harness.inactivity_selector.select)

    await _enqueue_inactivity(harness, tenant_id, user_id, offer_date)
    processed = await harness.drain()

    assert processed == 1
    harness.inactivity_selector.select.assert_not_awaited()
    assert await _run_status(harness, tenant_id, user_id, offer_date) is None
    scheduled_deadline = await harness.pool.fetchval(
        "SELECT next_attempt_at FROM job_queue WHERE tenant_id=$1 AND user_id=$2 "
        "AND job_type='inactivity_autonomous_generation' AND next_attempt_at=$3",
        tenant_id, user_id, deadline,
    )
    assert scheduled_deadline == deadline
