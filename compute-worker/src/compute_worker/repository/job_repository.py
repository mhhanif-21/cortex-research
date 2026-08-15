import json
import uuid
from typing import Optional, List
from datetime import datetime, timedelta, timezone
import asyncpg

from compute_worker.domain.job import Job, JobStatus, JobOutcome

RETRY_DELAY_HOURS = 4
MAX_ATTEMPTS_PER_DAY = 3


class WorkerJobRepository:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    async def claim_next(self, worker_id: str, now: datetime) -> Optional[Job]:
        """
        Atomically claims a queued or retryable job using FOR UPDATE SKIP LOCKED.
        Sets lease_owner to worker_id and lease_expires_at to now + 35 minutes.
        """
        query = """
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
                lease_expires_at = $1 + interval '35 minutes',
                heartbeat_at = $1,
                attempt_count = attempt_count + 1,
                updated_at = $1,
                version = version + 1
            FROM claimable
            WHERE job_queue.job_id = claimable.job_id
            RETURNING job_queue.*
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(query, now, worker_id)
            if row:
                return self._map_to_job(row)
            return None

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

    async def complete_atomically(self, job: Job, outcome: JobOutcome, error_reason: str = None) -> None:
        """
        Atomically marks a job outcome and records a job event.

        Retryable outcomes remain claimable only after the four-hour business
        delay. A retryable third attempt is normalized to terminal failure so
        the queue cannot exceed the daily attempt limit.
        """
        now = datetime.now(timezone.utc)
        retryable = (
            outcome == JobOutcome.RETRYABLE
            and job.attempt_count < MAX_ATTEMPTS_PER_DAY
        )
        if outcome == JobOutcome.SUCCEEDED:
            status = JobStatus.SUCCEEDED
        elif retryable:
            status = JobStatus.RETRYABLE
        else:
            status = JobStatus.FAILED
        next_attempt_at = (
            now + timedelta(hours=RETRY_DELAY_HOURS)
            if status == JobStatus.RETRYABLE
            else None
        )

        async with self.pool.acquire() as conn:
            async with conn.transaction():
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

                # 2. Insert event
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
        Updates status back to retryable (or failed if max attempts reached? 
        The design contract says "makes job reclaimable", so we set it back to retryable).
        """
        query = """
            UPDATE job_queue
            SET 
                status = (CASE WHEN attempt_count >= 3 THEN 'failed' ELSE 'retryable' END)::job_status,
                next_attempt_at = CASE
                    WHEN attempt_count >= 3 THEN NULL
                    ELSE $1 + interval '4 hours'
                END,
                error_reason = CASE WHEN attempt_count >= 3 THEN 'Max attempts exceeded due to lease expiration' ELSE error_reason END,
                lease_owner = NULL,
                lease_expires_at = NULL,
                updated_at = $1,
                version = version + 1
            WHERE status = 'running' AND lease_expires_at < $1
        """
        async with self.pool.acquire() as conn:
            # We use execute and check the status string to get affected rows.
            status = await conn.execute(query, now)
            # status string is like "UPDATE N"
            try:
                return int(status.split()[-1])
            except ValueError:
                return 0

    def _map_to_job(self, row: asyncpg.Record) -> Job:
        d = dict(row)
        return Job(**d)
