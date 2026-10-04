"""S5-E02 Docker/database evaluation for retry scheduling and atomic outcome."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from compute_worker.domain.job import JobOutcome
from compute_worker.repository.job_repository import WorkerJobRepository

from test_job_repository import setup_job


@pytest.mark.asyncio
async def test_s5_e02_retryable_outcome_is_durable_and_delayed_four_hours(db_pool):
    """RETRYABLE must remain retryable and must not be immediately claimable."""
    repository = WorkerJobRepository(db_pool)
    job_id = await setup_job(db_pool, status="running", attempt_count=1)
    now = datetime(2026, 8, 15, 10, 0, tzinfo=timezone.utc)

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM job_queue WHERE job_id = $1", job_id)
        job = repository._map_to_job(row)

    # The repository takes its completion timestamp internally; this asserts
    # the policy invariant from the persisted state, not an implementation time.
    await repository.complete_atomically(job, JobOutcome.RETRYABLE, "provider timeout")

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT status, next_attempt_at, error_reason FROM job_queue WHERE job_id = $1",
            job_id,
        )
        event = await conn.fetchrow(
            "SELECT event_type FROM job_events WHERE job_id = $1 ORDER BY created_at DESC LIMIT 1",
            job_id,
        )

    assert row["status"] == "retryable"
    assert row["error_reason"] == "provider timeout"
    assert row["next_attempt_at"] is not None
    assert row["next_attempt_at"] >= datetime.now(timezone.utc) + timedelta(hours=4) - timedelta(seconds=2)
    assert event["event_type"] == "job_retryable"


@pytest.mark.asyncio
async def test_s5_e02_expired_lease_schedules_next_attempt_after_four_hours(db_pool):
    """Lease reclaim must honor the business retry spacing."""
    repository = WorkerJobRepository(db_pool)
    now = datetime(2026, 8, 15, 10, 0, tzinfo=timezone.utc)
    job_id = await setup_job(
        db_pool,
        status="running",
        lease_expires_at=now - timedelta(minutes=5),
        attempt_count=1,
    )

    assert await repository.reclaim_expired(now) == 1

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT status, next_attempt_at FROM job_queue WHERE job_id = $1",
            job_id,
        )

    assert row["status"] == "retryable"
    assert row["next_attempt_at"] == now + timedelta(hours=4)


@pytest.mark.asyncio
async def test_s5_e02_atomic_completion_never_marks_retryable_as_success(db_pool):
    """A retryable outcome cannot create a succeeded job event."""
    repository = WorkerJobRepository(db_pool)
    job_id = await setup_job(db_pool, status="running", attempt_count=1)

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM job_queue WHERE job_id = $1", job_id)
        job = repository._map_to_job(row)

    await repository.complete_atomically(job, JobOutcome.RETRYABLE, "transient failure")

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT status FROM job_queue WHERE job_id = $1", job_id)
        success_events = await conn.fetchval(
            "SELECT count(*) FROM job_events WHERE job_id = $1 AND event_type = 'job_succeeded'",
            job_id,
        )

    assert row["status"] == "retryable"
    assert success_events == 0


@pytest.mark.asyncio
async def test_s5_e02_third_retryable_attempt_becomes_terminal(db_pool):
    """The queue must not schedule a fourth attempt in the same day."""
    repository = WorkerJobRepository(db_pool)
    job_id = await setup_job(db_pool, status="running", attempt_count=3)

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM job_queue WHERE job_id = $1", job_id)
        job = repository._map_to_job(row)

    await repository.complete_atomically(job, JobOutcome.RETRYABLE, "third attempt timeout")

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT status, next_attempt_at FROM job_queue WHERE job_id = $1",
            job_id,
        )
        event = await conn.fetchrow(
            "SELECT event_type, payload FROM job_events WHERE job_id = $1",
            job_id,
        )

    assert row["status"] == "failed"
    assert row["next_attempt_at"] is None
    assert event["event_type"] == "job_failed"


@pytest.mark.asyncio
async def test_s5_e02_next_business_day_allows_retry_after_three_prior_attempts(db_pool):
    """Three attempts on yesterday's business day must not block today."""
    repository = WorkerJobRepository(db_pool)
    previous_day = datetime(2026, 8, 14, 10, 0, tzinfo=timezone.utc)
    today = datetime(2026, 8, 15, 10, 0, tzinfo=timezone.utc)
    job_id = await setup_job(
        db_pool,
        status="running",
        attempt_count=3,
        attempt_started_at=previous_day,
    )

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM job_queue WHERE job_id = $1", job_id)
        job = repository._map_to_job(row)

    await repository.complete_atomically(
        job,
        JobOutcome.RETRYABLE,
        "next-day transient failure",
        now=today,
    )

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT status, next_attempt_at FROM job_queue WHERE job_id = $1",
            job_id,
        )

    assert row["status"] == "retryable"
    assert row["next_attempt_at"] == today + timedelta(hours=4)


@pytest.mark.asyncio
async def test_s5_e02_expired_lease_after_day_boundary_is_retryable(db_pool):
    """Lease reclaim uses the business-day window, not lifetime count."""
    repository = WorkerJobRepository(db_pool)
    previous_day = datetime(2026, 8, 14, 10, 0, tzinfo=timezone.utc)
    today = datetime(2026, 8, 15, 10, 0, tzinfo=timezone.utc)
    job_id = await setup_job(
        db_pool,
        status="running",
        lease_expires_at=today - timedelta(minutes=5),
        attempt_count=3,
        attempt_started_at=previous_day,
    )

    assert await repository.reclaim_expired(today) == 1

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT status, next_attempt_at FROM job_queue WHERE job_id = $1",
            job_id,
        )

    assert row["status"] == "retryable"
    assert row["next_attempt_at"] == today + timedelta(hours=4)
