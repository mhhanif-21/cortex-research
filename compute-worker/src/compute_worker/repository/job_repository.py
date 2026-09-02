import os
import json
import uuid
from typing import Optional
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import asyncpg

from compute_worker.domain.job import Job, JobStatus, JobOutcome

DEFAULT_RETRY_DELAY_HOURS = 4
DEFAULT_MAX_ATTEMPTS_PER_DAY = 3
DEFAULT_ATTEMPT_TIMEOUT_MINUTES = 35
BUSINESS_TIMEZONE = ZoneInfo("Asia/Jakarta")

# Module constants preserved for backwards compatibility
RETRY_DELAY_HOURS = DEFAULT_RETRY_DELAY_HOURS
MAX_ATTEMPTS_PER_DAY = DEFAULT_MAX_ATTEMPTS_PER_DAY


def get_retry_delay_hours() -> float:
    raw = os.getenv("REPORT_RETRY_DELAY_HOURS")
    if raw is not None and raw.strip():
        try:
            val = float(raw.strip())
            if val > 0:
                return val
        except ValueError:
            pass
    return float(DEFAULT_RETRY_DELAY_HOURS)


def get_max_attempts_per_day() -> int:
    raw = os.getenv("REPORT_MAX_ATTEMPTS_PER_DAY")
    if raw is not None and raw.strip():
        try:
            val = int(raw.strip())
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_MAX_ATTEMPTS_PER_DAY


def get_attempt_timeout_minutes() -> int:
    raw = os.getenv("REPORT_ATTEMPT_TIMEOUT_MINUTES")
    if raw is not None and raw.strip():
        try:
            val = int(raw.strip())
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_ATTEMPT_TIMEOUT_MINUTES


def _utc_business_day_bounds(now: datetime) -> tuple[datetime, datetime]:
    """Return the UTC bounds of the product's current Asia/Jakarta day.

    Queue timestamps remain UTC in PostgreSQL.  The retry policy is a business
    rule, so the daily window must be calculated in the product timezone rather
    than from the worker host's local timezone.
    """

    if now.tzinfo is None:
        raise ValueError("retry-policy timestamps must be timezone-aware")
    utc_now = now.astimezone(timezone.utc)
    local_now = utc_now.astimezone(BUSINESS_TIMEZONE)
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    local_end = local_start + timedelta(days=1)
    return (
        local_start.astimezone(timezone.utc),
        local_end.astimezone(timezone.utc),
    )


class WorkerJobRepository:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    async def claim_next(self, worker_id: str, now: datetime) -> Optional[Job]:
        """
        Atomically claims a queued or retryable job using FOR UPDATE SKIP LOCKED.
        Sets lease_owner to worker_id and lease_expires_at to now + attempt timeout minutes.
        """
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
                return self._map_to_job(row)

    async def renew_lease(self, job_id: uuid.UUID, until: datetime) -> None:
        """
        Renews the heartbeat and lease expiry for a running job.
        """
        query = """
            UPDATE job_queue
            SET 
                heartbeat_at = $2,
                lease_expires_at = $3,
                updated_at = $2,
                version = version + 1
            WHERE job_id = $1 AND status = 'running'
        """
        now = datetime.now(timezone.utc)
        async with self.pool.acquire() as conn:
            await conn.execute(query, job_id, now, until)

    async def complete_atomically(
        self,
        job: Job,
        outcome: JobOutcome,
        error_reason: str = None,
        now: Optional[datetime] = None,
    ) -> None:
        """
        Atomically marks a job outcome, closes its attempt, and records an event.

        Retry decisions use attempts started during the current product
        business day. A retryable outcome on the third same-day attempt is
        normalized to terminal failure so the queue cannot exceed the daily
        attempt limit.
        """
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
                    "SELECT job_id FROM job_queue WHERE job_id = $1 FOR UPDATE",
                    job.id,
                )
                if job_row is None:
                    raise ValueError("job does not exist")
                # A v2 artifact writer may commit the report and terminal job
                # state in one transaction before LeaseManager receives the
                # handler outcome.  Treat the follow-up success completion as
                # an idempotent no-op rather than emitting a duplicate event.
                status_row = await conn.fetchrow(
                    "SELECT status FROM job_queue WHERE job_id = $1",
                    job.id,
                )
                if status_row is not None and str(status_row["status"]) == "succeeded" and outcome == JobOutcome.SUCCEEDED:
                    return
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

                # 3. If this was a report generation job and reached terminal failure,
                # atomically transition paper status from processing to report_failed.
                if status == JobStatus.FAILED and job.type in {"report_generation_v2", "report_generation", "generate_report"}:
                    if job.business_key:
                        paper_id_str = str(job.business_key).rsplit(":", 1)[-1]
                        try:
                            paper_id = uuid.UUID(paper_id_str)
                            await conn.execute(
                                """
                                UPDATE papers
                                SET status = 'report_failed'::paper_status,
                                    updated_at = $2,
                                    version = version + 1
                                WHERE id = $1
                                  AND tenant_id = $3
                                  AND user_id = $4
                                  AND status = 'processing'
                                """,
                                paper_id,
                                now,
                                job.tenant_id,
                                job.user_id,
                            )
                        except (ValueError, TypeError):
                            pass

                # 4. Insert event
                event_type = f"job_{status.value}"
                payload = json.dumps({"outcome": status.value, "error_reason": error_reason})
                
                query_event = """
                    INSERT INTO job_events (id, job_id, event_type, payload, correlation_id, created_at, updated_at)
                    VALUES ($1, $2, $3, $4::jsonb, $5, $6, $6)
                """
                await conn.execute(query_event, uuid.uuid4(), job.id, event_type, payload, job.correlation_id, now)

    async def reclaim_expired(self, now: datetime) -> int:
        """
        Reclaims jobs that are running but their lease has expired.
        Uses the current product business-day attempt window and terminalizes
        the job only after the maximum same-day attempts have been reached.
        """
        if now.tzinfo is None:
            raise ValueError("reclaim timestamp must be timezone-aware")
        now = now.astimezone(timezone.utc)
        day_start, day_end = _utc_business_day_bounds(now)
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                expired_jobs = await conn.fetch(
                    """
                    SELECT job_id, attempt_count, error_reason
                    FROM job_queue
                    WHERE status = 'running' AND lease_expires_at < $1
                    FOR UPDATE
                    """,
                    now,
                )
                for row in expired_jobs:
                    attempts_today = await conn.fetchval(
                        """
                        SELECT count(*)
                        FROM job_attempts
                        WHERE job_id = $1
                          AND started_at >= $2
                          AND started_at < $3
                        """,
                        row["job_id"],
                        day_start,
                        day_end,
                    )
                    max_attempts = get_max_attempts_per_day()
                    retry_delay_hours = get_retry_delay_hours()
                    terminal = int(attempts_today or 0) >= max_attempts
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
                    await conn.execute(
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
                        now,
                        status.value,
                        next_attempt_at,
                        error_reason,
                        row["job_id"],
                    )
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
                        row["job_id"],
                        row["attempt_count"],
                        status.value,
                        now,
                        error_reason,
                    )
                return len(expired_jobs)

    def _map_to_job(self, row: asyncpg.Record) -> Job:
        d = dict(row)
        return Job(**d)
