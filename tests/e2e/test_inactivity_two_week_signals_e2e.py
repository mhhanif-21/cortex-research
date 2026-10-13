"""E2E jendela sinyal 14 hari dan fallback goal pada repositori inactivity."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from compute_worker.domain.job import Job, JobStatus
from compute_worker.service.inactivity_generation_repository import (
    AsyncpgInactivityRepository,
)
from compute_worker.service.inactivity_generation_support import DEFAULT_RESEARCH_GOAL

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")


def _today() -> date:
    """Mengembalikan tanggal lokal Jakarta agar jendela sinyal selaras dengan repositori."""

    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


def _build_job(tenant_id: UUID, user_id: UUID) -> Job:
    """Membangun Job valid untuk pemanggilan load_context tanpa antrean."""

    now = datetime.now(timezone.utc)
    return Job(
        job_id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="inactivity_autonomous_generation",
        status=JobStatus.QUEUED,
        created_at=now,
        updated_at=now,
    )


async def _seed_research_goal(pool, tenant_id: UUID, user_id: UUID, goal_text: str) -> None:
    """Menyisipkan satu research goal aktif untuk scope pengguna."""

    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO research_goals(id, tenant_id, user_id, goal_text, effective_from)
               VALUES($1, $2, $3, $4, now())""",
            uuid4(),
            tenant_id,
            user_id,
            goal_text,
        )


async def _seed_compressed_signal(
    pool,
    tenant_id: UUID,
    user_id: UUID,
    report_id: UUID,
    payload: dict,
    created_at: datetime,
) -> None:
    """Menyisipkan compressed signal dengan waktu terbit yang dikendalikan uji."""

    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO compressed_signals(id, tenant_id, user_id, report_id, schema_version, payload, created_at)
               VALUES($1, $2, $3, $4, $5, $6::jsonb, $7)""",
            uuid4(),
            tenant_id,
            user_id,
            report_id,
            f"e2e-{uuid4()}",
            json.dumps(payload),
            created_at,
        )


@pytest.mark.asyncio
async def test_load_context_filters_signals_to_fourteen_day_window(harness):
    """Sinyal lebih tua dari 14 hari diabaikan; goal dan kuota aktif tetap terbaca."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool,
        tenant_id,
        user_id,
        generation_config={"min_reports": 2, "max_reports": 3},
    )
    goal_text = "Fokus pada efisiensi model bahasa."
    await _seed_research_goal(harness.pool, tenant_id, user_id, goal_text)
    paper_ids = await seed.seed_papers(harness.pool, tenant_id, user_id, ("2601.90001",))

    async with harness.pool.acquire() as conn:
        report_id = uuid4()
        await conn.execute(
            """INSERT INTO reports(id, tenant_id, user_id, paper_id, status)
               VALUES($1, $2, $3, $4, 'report_ready')""",
            report_id,
            tenant_id,
            user_id,
            paper_ids[0],
        )

    recent_payload = {"main_topic": "recent window signal"}
    stale_payload = {"main_topic": "stale window signal"}
    now = datetime.now(timezone.utc)
    await _seed_compressed_signal(
        harness.pool, tenant_id, user_id, report_id, recent_payload, now - timedelta(days=3)
    )
    await _seed_compressed_signal(
        harness.pool, tenant_id, user_id, report_id, stale_payload, now - timedelta(days=20)
    )

    repository = AsyncpgInactivityRepository(harness.pool)
    goal, signals, candidates, minimum, maximum = await repository.load_context(
        _build_job(tenant_id, user_id), _today()
    )

    assert goal == goal_text
    assert signals == [recent_payload]
    assert (minimum, maximum) == (2, 3)
    assert len(candidates) == 1


@pytest.mark.asyncio
async def test_load_context_without_signals_falls_back_to_default_goal(harness):
    """Tanpa research goal aktif dan compressed signal, goal default dipakai."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id)
    async with harness.pool.acquire() as conn:
        # Memastikan tidak ada sinyal tersisa sehingga fallback goal benar-benar diuji.
        await conn.execute(
            "DELETE FROM compressed_signals WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    repository = AsyncpgInactivityRepository(harness.pool)
    goal, signals, candidates, minimum, maximum = await repository.load_context(
        _build_job(tenant_id, user_id), _today()
    )

    assert goal == DEFAULT_RESEARCH_GOAL
    assert signals == []
    assert (minimum, maximum) == (1, 4)
    assert candidates == []
