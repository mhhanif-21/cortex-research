"""Repository asyncpg untuk klaim, heartbeat, dan penyelesaian job queue worker."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import asyncpg

from compute_worker.domain.job import Job, JobStatus, JobOutcome
from compute_worker.repository.job_retry_policy import (
    _utc_business_day_bounds,
    get_attempt_timeout_minutes,
    get_max_attempts_per_day,
    get_retry_delay_hours,
)
from compute_worker.repository.report_paper_state import mark_report_paper_processing, mark_report_paper_failed

logger = logging.getLogger(__name__)


class WorkerJobRepository:
    """Repository akses database untuk klaim dan pembaruan job worker."""
    def __init__(self, pool: asyncpg.Pool):
        """Mengikat pool untuk operasi WorkerJobRepository."""
        self.pool = pool

    async def claim_next(self, worker_id: str, now: datetime) -> Optional[Job]:
        """Mengklaim satu job dan attempt secara atomik dengan lease sesuai konfigurasi."""
        timeout_minutes = get_attempt_timeout_minutes()
        query = f"""
            WITH claimable AS (
                SELECT job_id
                FROM job_queue
                WHERE status IN ('queued', 'retryable')
                  AND (next_attempt_at IS NULL OR next_attempt_at <= $1)
                ORDER BY priority DESC, created_at ASC
                LIMIT 1
                FOR UPDATE SKIP LOCKED
            )
            UPDATE job_queue
            SET 
                status = 'running',
                lease_owner = $2,
                lease_expires_at = $1 + interval '{int(timeout_minutes)} minutes',
                heartbeat_at = $1,
                attempt_count = attempt_count + 1,
                updated_at = $1,
                version = version + 1
            FROM claimable
            WHERE job_queue.job_id = claimable.job_id
            RETURNING job_queue.*
        """
        if now.tzinfo is None:
            raise ValueError("claim timestamp must be timezone-aware")
        now = now.astimezone(timezone.utc)

        async with self.pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(query, now, worker_id)
                if row is None:
                    return None

                # The attempt history is the authoritative source for the
                # same-day retry window.  Keep job_queue.attempt_count as a
                # monotonic diagnostic counter, but do not use it as a daily
                # policy counter because it survives day boundaries.
                await conn.execute(
                    """
                    INSERT INTO job_attempts
                        (id, job_id, attempt_number, started_at, status,
                         created_at, updated_at)
                    VALUES ($1, $2, $3, $4, 'running', $4, $4)
                    ON CONFLICT (job_id, attempt_number) DO NOTHING
                    """,
                    uuid.uuid4(),
                    row["job_id"],
                    row["attempt_count"],
                    now,
                )
                await mark_report_paper_processing(conn, row, now)
                return self._map_to_job(row)

    async def renew_lease(self, job: Job, until: datetime, *, now: datetime | None = None) -> bool:
        """Memperbarui lease hanya selama pemilik dan attempt yang diklaim masih aktif."""
        query = """
            UPDATE job_queue
            SET 
                heartbeat_at = $2,
                lease_expires_at = $3,
                updated_at = $2,
                version = version + 1
            WHERE job_id = $1 AND status = 'running'
              AND lease_owner = $4 AND attempt_count = $5 AND lease_expires_at > $2
        """
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None or until.tzinfo is None or until <= now:
            raise ValueError("lease timestamps must be aware and expiry must be in the future")
        async with self.pool.acquire() as conn:
            result = await conn.execute(query, job.id, now, until, job.lease_owner, job.attempt_count)
        return result == "UPDATE 1"

    async def complete_atomically(
        self,
        job: Job,
        outcome: JobOutcome,
        error_reason: str = None,
        now: Optional[datetime] = None,
    ) -> bool:
        """Menutup attempt yang masih dimiliki beserta event dan batas retry harian."""
        explicit_now = now is not None
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None:
            raise ValueError("completion timestamp must be timezone-aware")
        now = now.astimezone(timezone.utc)
        retryable = (
            outcome == JobOutcome.RETRYABLE
        )

        async with self.pool.acquire() as conn:
            async with conn.transaction():
                # Serialize completion decisions for this queue row so the
                # attempt count and terminal/retry outcome are one atomic
                # state transition under concurrent callbacks.
                job_row = await conn.fetchrow(
                    "SELECT status, lease_owner, lease_expires_at, attempt_count FROM job_queue WHERE job_id = $1 FOR UPDATE",
                    job.id,
                )
                if job_row is None:
                    raise ValueError("job does not exist")
                if not explicit_now:
                    now = datetime.now(timezone.utc)
                # Callback usang tidak boleh mengubah antrean, attempt, paper, atau event.
                if (
                    str(job_row["status"]) != "running"
                    or not job.lease_owner
                    or job_row["lease_owner"] != job.lease_owner
                    or job_row["attempt_count"] != job.attempt_count
                    or job_row["lease_expires_at"] is None
                    or job_row["lease_expires_at"] <= now
                ):
                    logger.info("Ignored stale completion", extra={"job_id": str(job.id), "attempt_count": job.attempt_count})
                    return False
                day_start, day_end = _utc_business_day_bounds(now)
                attempts_today = await conn.fetchval(
                    """
                    SELECT count(*)
                    FROM job_attempts
                    WHERE job_id = $1
                      AND started_at >= $2
                      AND started_at < $3
                    """,
                    job.id,
                    day_start,
                    day_end,
                )
                max_attempts = get_max_attempts_per_day()
                retry_delay_hours = get_retry_delay_hours()
                retryable = (
                    retryable and int(attempts_today or 0) < max_attempts
                )
                if outcome == JobOutcome.SUCCEEDED:
                    status = JobStatus.SUCCEEDED
                elif outcome == JobOutcome.CANCELLED:
                    status = JobStatus.CANCELLED
                elif retryable:
                    status = JobStatus.RETRYABLE
                else:
                    status = JobStatus.FAILED
                next_attempt_at = (
                    now + timedelta(hours=retry_delay_hours)
                    if status == JobStatus.RETRYABLE
                    else None
                )

                # 1. Update job queue
                query_queue = """
                    UPDATE job_queue
                    SET 
                        status = $2,
                        next_attempt_at = $5,
                        error_reason = $3,
                        lease_owner = NULL,
                        lease_expires_at = NULL,
                        updated_at = $4,
                        version = version + 1
                    WHERE job_id = $1
                """
                await conn.execute(
                    query_queue,
                    job.id,
                    status.value,
                    error_reason,
                    now,
                    next_attempt_at,
                )

                # 2. Close the current attempt in the same transaction.  The
                # row may be absent for a legacy/manual fixture; the queue
                # outcome remains authoritative in that case.
                await conn.execute(
                    """
                    UPDATE job_attempts
                    SET status = $3::job_status,
                        finished_at = $4,
                        error_code = $5,
                        updated_at = $4,
                        version = version + 1
                    WHERE job_id = $1
                      AND attempt_number = $2
                      AND finished_at IS NULL
                    """,
                    job.id,
                    job.attempt_count,
                    status.value,
                    now,
                    error_reason,
                )

                if status == JobStatus.FAILED:
                    await mark_report_paper_failed(conn, job.model_dump(by_alias=True), now)

                # 4. Insert event
                event_type = f"job_{status.value}"
                payload = json.dumps({"outcome": status.value, "error_reason": error_reason})
                
                query_event = """
                    INSERT INTO job_events (id, job_id, event_type, payload, correlation_id, created_at, updated_at)
                    VALUES ($1, $2, $3, $4::jsonb, $5, $6, $6)
                """
                await conn.execute(query_event, uuid.uuid4(), job.id, event_type, payload, job.correlation_id, now)
                return True

    async def reclaim_expired(self, now: datetime) -> int:
        """Mengembalikan lease kedaluwarsa ke retry atau gagal sesuai jumlah attempt harian."""
        if now.tzinfo is None:
            raise ValueError("reclaim timestamp must be timezone-aware")
        now = now.astimezone(timezone.utc)
        day_start, day_end = _utc_business_day_bounds(now)
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                expired_jobs = await conn.fetch(
                    """
                    SELECT job_id, attempt_count, error_reason, tenant_id, user_id, job_type, business_key
                    FROM job_queue
                    WHERE status = 'running' AND lease_expires_at < $1
                    FOR UPDATE
                    """,
                    now,
                )
                attempt_rows = await conn.fetch(
                    """
                    SELECT job_id, count(*) AS attempts_today
                    FROM job_attempts
                    WHERE job_id = ANY($1)
                      AND started_at >= $2
                      AND started_at < $3
                    GROUP BY job_id
                    """,
                    [row["job_id"] for row in expired_jobs],
                    day_start,
                    day_end,
                )
                attempts_by_job = {
                    row["job_id"]: int(row["attempts_today"] or 0) for row in attempt_rows
                }
                max_attempts = get_max_attempts_per_day()
                retry_delay_hours = get_retry_delay_hours()
                queue_updates: list[tuple] = []
                attempt_updates: list[tuple] = []
                for row in expired_jobs:
                    terminal = attempts_by_job.get(row["job_id"], 0) >= max_attempts
                    if terminal:
                        await mark_report_paper_failed(conn, row, now)
                    status = JobStatus.FAILED if terminal else JobStatus.RETRYABLE
                    error_reason = (
                        "Max attempts exceeded due to lease expiration"
                        if terminal
                        else row["error_reason"]
                    )
                    next_attempt_at = (
                        None
                        if terminal
                        else now + timedelta(hours=retry_delay_hours)
                    )
                    queue_updates.append((now, status.value, next_attempt_at, error_reason, row["job_id"]))
                    attempt_updates.append((row["job_id"], row["attempt_count"], status.value, now, error_reason))
                await conn.executemany(
                    """
                    UPDATE job_queue
                    SET status = $2::job_status,
                        next_attempt_at = $3,
                        error_reason = $4,
                        lease_owner = NULL,
                        lease_expires_at = NULL,
                        updated_at = $1,
                        version = version + 1
                    WHERE job_id = $5
                    """,
                    queue_updates,
                )
                await conn.executemany(
                    """
                    UPDATE job_attempts
                    SET status = $3::job_status,
                        finished_at = $4,
                        error_code = $5,
                        updated_at = $4,
                        version = version + 1
                    WHERE job_id = $1
                      AND attempt_number = $2
                      AND finished_at IS NULL
                    """,
                    attempt_updates,
                )
                return len(expired_jobs)

    def _map_to_job(self, row: asyncpg.Record) -> Job:
        """Memetakan baris antrean PostgreSQL menjadi job worker bertipe."""
        d = dict(row)
        return Job(**d)
