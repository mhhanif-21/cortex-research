"""Adaptor transaksi PostgreSQL untuk batas publikasi laporan atomik."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.service.artifact_writer_models import (
    ArtifactStateError,
    ValidatedReport,
)


class ArtifactWriterRepository(Protocol):
    """Port for the single transaction used by `ArtifactWriter`."""

    async def persist_success(
        self,
        outcome: ValidatedReport,
        job: Job,
        worker_id: str,
        now: datetime,
    ) -> JobOutcome:
        """Persist a new outcome or return an existing idempotent outcome."""


class AsyncpgArtifactWriterRepository:
    """PostgreSQL transaction adapter for the ArtifactWriter port.

    All writes occur after the job row is locked. Any failed statement raises
    inside `conn.transaction`, which makes PostgreSQL roll back every earlier
    insert/update in this completion attempt.
    """

    def __init__(self, pool) -> None:
        self.pool = pool

    async def persist_success(
        self,
        outcome: ValidatedReport,
        job: Job,
        worker_id: str,
        now: datetime,
    ) -> JobOutcome:
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                job_row = await conn.fetchrow(
                    "SELECT * FROM job_queue WHERE job_id = $1 FOR UPDATE",
                    job.id,
                )
                if job_row is None:
                    raise ArtifactStateError("job does not exist")

                status = str(job_row["status"])
                if status == "succeeded":
                    return await self._duplicate_success(conn, outcome, job.id)
                if status in {"failed", "cancelled"}:
                    raise ArtifactStateError(
                        f"terminal job cannot publish report: {status}"
                    )
                self._assert_job_scope_and_lease(job_row, job, worker_id, now)

                paper_row = await conn.fetchrow(
                    """
                    SELECT id, tenant_id, user_id, status
                    FROM papers
                    WHERE id = $1
                    FOR UPDATE
                    """,
                    outcome.paper_id,
                )
                if paper_row is None:
                    raise ArtifactStateError("paper does not exist")
                if (
                    paper_row["tenant_id"] != outcome.tenant_id
                    or paper_row["user_id"] != outcome.user_id
                ):
                    raise ArtifactStateError("paper scope does not match outcome scope")
                if str(paper_row["status"]) != "processing":
                    raise ArtifactStateError(
                        f"paper is not processing: {paper_row['status']}"
                    )

                report_id = uuid4()
                signal_id = uuid4()
                await conn.execute(
                    """
                    INSERT INTO reports
                        (id, tenant_id, user_id, paper_id, job_id,
                         content_markdown, content_hash, status, generated_at,
                         created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, 'report_ready',
                            $8, $8, $8, 1)
                    """,
                    report_id,
                    outcome.tenant_id,
                    outcome.user_id,
                    outcome.paper_id,
                    job.id,
                    outcome.content_markdown,
                    outcome.content_hash,
                    now,
                )
                await conn.execute(
                    """
                    INSERT INTO report_signals
                        (id, tenant_id, user_id, report_id, schema_version,
                         signal_json, signal_hash, created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7, $8, $8, 1)
                    """,
                    signal_id,
                    outcome.tenant_id,
                    outcome.user_id,
                    report_id,
                    outcome.signal.schema_version,
                    json.dumps(outcome.signal_json, ensure_ascii=False),
                    outcome.signal_hash,
                    now,
                )
                for tag in outcome.tags:
                    await conn.execute(
                        """
                        INSERT INTO report_contribution_tags
                            (id, tenant_id, user_id, report_id, dimension,
                             tag_code, created_at, updated_at, version)
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $7, 1)
                        """,
                        uuid4(),
                        outcome.tenant_id,
                        outcome.user_id,
                        report_id,
                        tag.dimension,
                        tag.tag_code,
                        now,
                    )

                paper_updated = await conn.execute(
                    """
                    UPDATE papers
                    SET status = 'report_ready', updated_at = $2, version = version + 1
                    WHERE id = $1 AND tenant_id = $3 AND user_id = $4
                      AND status = 'processing'
                    """,
                    outcome.paper_id,
                    now,
                    outcome.tenant_id,
                    outcome.user_id,
                )
                self._assert_affected(paper_updated, "paper status update")

                await conn.execute(
                    """
                    INSERT INTO exclusions
                        (id, tenant_id, user_id, paper_id, reason,
                         created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, 'report_generated', $5, $5, 1)
                    ON CONFLICT (user_id, paper_id) DO NOTHING
                    """,
                    uuid4(),
                    outcome.tenant_id,
                    outcome.user_id,
                    outcome.paper_id,
                    now,
                )

                job_updated = await conn.execute(
                    """
                    UPDATE job_queue
                    SET status = 'succeeded', error_reason = NULL,
                        lease_owner = NULL, lease_expires_at = NULL,
                        updated_at = $2, version = version + 1
                    WHERE job_id = $1 AND tenant_id = $3 AND user_id = $4
                      AND status = 'running' AND lease_owner = $5
                      AND lease_expires_at > $2
                    """,
                    job.id,
                    now,
                    outcome.tenant_id,
                    outcome.user_id,
                    worker_id,
                )
                self._assert_affected(job_updated, "job terminal update")

                event_payload = {
                    "outcome": JobOutcome.SUCCEEDED.value,
                    "report_id": str(report_id),
                    "signal_id": str(signal_id),
                    "asset_refs": list(outcome.asset_refs),
                }
                await conn.execute(
                    """
                    INSERT INTO job_events
                        (id, job_id, event_type, payload, correlation_id,
                         created_at, updated_at)
                    VALUES ($1, $2, 'job_succeeded', $3::jsonb, $4, $5, $5)
                    """,
                    uuid4(),
                    job.id,
                    json.dumps(event_payload, ensure_ascii=False),
                    job.correlation_id,
                    now,
                )
                return JobOutcome.SUCCEEDED

    async def _duplicate_success(self, conn, outcome: ValidatedReport, job_id: UUID) -> JobOutcome:
        row = await conn.fetchrow(
            """
            SELECT id, content_hash
            FROM reports
            WHERE job_id = $1 AND deleted_at IS NULL
            ORDER BY created_at ASC
            LIMIT 1
            """,
            job_id,
        )
        if row is None or row["content_hash"] != outcome.content_hash:
            raise ArtifactStateError("succeeded job has no matching report outcome")
        return JobOutcome.SUCCEEDED

    @staticmethod
    def _assert_job_scope_and_lease(row, job: Job, worker_id: str, now: datetime) -> None:
        if row["tenant_id"] != job.tenant_id or row["user_id"] != job.user_id:
            raise ArtifactStateError("job scope does not match caller job")
        if str(row["status"]) != "running":
            raise ArtifactStateError(f"job is not running: {row['status']}")
        if row["lease_owner"] != worker_id:
            raise ArtifactStateError("worker does not own job lease")
        if row["lease_expires_at"] is None or row["lease_expires_at"] <= now:
            raise ArtifactStateError("job lease is expired")

    @staticmethod
    def _assert_affected(status: str, operation: str) -> None:
        affected = int(status.split()[-1])
        if affected != 1:
            raise ArtifactStateError(f"{operation} affected {affected} rows")
