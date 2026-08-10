"""Atomic report outcome validation and persistence boundary.

The service accepts only output that already passed the S5-T05 quality gate.
The PostgreSQL adapter owns one transaction covering every user-visible report
side effect; a partial artifact must never be published as a successful job.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping, Optional, Protocol, Sequence
from uuid import UUID, uuid4

from contracts.report_schemas import CanonicalReportEnvelope, CanonicalSignalEnvelope
from compute_worker.domain.job import Job, JobOutcome

logger = logging.getLogger(__name__)


class ArtifactValidationError(ValueError):
    """Raised before database writes when the validated outcome is unsafe."""


class ArtifactStateError(RuntimeError):
    """Raised when job, lease, paper, or tenant state cannot be safely advanced."""


@dataclass(frozen=True)
class ReportContributionTag:
    """One already-classified report tag; taxonomy computation is out of scope."""

    dimension: str
    tag_code: str

    def __post_init__(self) -> None:
        if not self.dimension.strip() or not self.tag_code.strip():
            raise ArtifactValidationError("report tag dimension and code must be non-blank")


@dataclass(frozen=True)
class ValidatedReport:
    """Complete report/signal outcome handed to `ArtifactWriter`.

    Args:
        tenant_id, user_id, paper_id, job_id: Scope and idempotency identity.
        report: Canonical Markdown envelope from the contract package.
        signal: Canonical signal envelope from the contract package.
        tags: Precomputed contribution tags; this task does not infer taxonomy.
        asset_refs: Renderer/object-storage references recorded in the job event.

    The constructor enforces cross-envelope lineage and quality invariants so
    the repository never has to guess whether two outputs belong together.
    """

    tenant_id: UUID
    user_id: UUID
    paper_id: UUID
    job_id: UUID
    report: CanonicalReportEnvelope
    signal: CanonicalSignalEnvelope
    tags: tuple[ReportContributionTag, ...] = ()
    asset_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        """Recheck mutable nested Pydantic envelopes immediately before persistence."""
        if not isinstance(self.report, CanonicalReportEnvelope):
            raise ArtifactValidationError("report must be CanonicalReportEnvelope")
        if not isinstance(self.signal, CanonicalSignalEnvelope):
            raise ArtifactValidationError("signal must be CanonicalSignalEnvelope")
        if self.report.status != "complete" or self.signal.status != "complete":
            raise ArtifactValidationError("only complete report and signal may be persisted")
        if self.report.lineage.job_id != self.job_id or self.signal.lineage.job_id != self.job_id:
            raise ArtifactValidationError("report and signal lineage must match job_id")
        if self.report.lineage.run_id != self.signal.lineage.run_id:
            raise ArtifactValidationError("report and signal must share report_run lineage")
        if not self.report.quality.passed:
            raise ArtifactValidationError("report quality gate did not pass")
        if self.signal.quality.validation_status == "failed":
            raise ArtifactValidationError("signal quality validation failed")
        if any(not ref.strip() for ref in self.asset_refs):
            raise ArtifactValidationError("asset_refs must not contain blank values")

    @property
    def content_markdown(self) -> str:
        """Return the validated human-readable Markdown payload."""
        return self.report.data.markdown_content

    @property
    def content_hash(self) -> str:
        """Return the deterministic hash persisted with the report row."""
        return _sha256_text(self.content_markdown)

    @property
    def signal_json(self) -> dict[str, object]:
        """Return the canonical signal envelope as JSON-compatible data."""
        return self.signal.model_dump(mode="json")

    @property
    def signal_hash(self) -> str:
        """Return a stable hash for the canonical serialized signal envelope."""
        canonical = json.dumps(
            self.signal_json,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return _sha256_text(canonical)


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


class ReportCompletionNotifier(Protocol):
    """Post-commit hook for a report completion notification."""

    async def notify_report_complete(
        self, outcome: ValidatedReport, job: Job
    ) -> object:
        """Persist/deliver the event without owning the report transaction."""


class ArtifactWriter:
    """Validate and delegate one atomic report completion.

    The worker lease is checked by the transaction adapter against the locked
    database row, not trusted from a stale `Job` object supplied by the caller.
    """

    def __init__(
        self,
        repository: ArtifactWriterRepository,
        worker_id: str,
        report_notifier: Optional[ReportCompletionNotifier] = None,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id is required")
        self._repository = repository
        self._worker_id = worker_id
        self._report_notifier = report_notifier

    async def persist_report(
        self,
        outcome: ValidatedReport,
        job: Job,
        *,
        now: Optional[datetime] = None,
    ) -> JobOutcome:
        """Atomically persist report, signal, paper, exclusion, and job success.

        Raises:
            ArtifactValidationError: output identity/quality is invalid.
            ArtifactStateError: current database state or lease is unsafe.
            Exception: repository/database errors propagate after transaction
                rollback so the caller can map them to the job retry policy.
        """
        if outcome.job_id != job.id:
            raise ArtifactValidationError("outcome job_id does not match job")
        if outcome.tenant_id != job.tenant_id or outcome.user_id != job.user_id:
            raise ArtifactValidationError("outcome scope does not match job scope")
        outcome.validate()
        timestamp = now or datetime.now(timezone.utc)
        result = await self._repository.persist_success(
            outcome=outcome,
            job=job,
            worker_id=self._worker_id,
            now=timestamp,
        )
        if result == JobOutcome.SUCCEEDED and self._report_notifier:
            try:
                await self._report_notifier.notify_report_complete(outcome, job)
            except Exception:
                # The report transaction has already committed.  Notification
                # persistence/provider errors must not turn a durable success
                # into a retryable job or create duplicate report artifacts.
                logger.warning(
                    "Report completion notification failed after commit",
                    extra={"job_id": str(job.id)},
                )
        return result


class AsyncpgArtifactWriterRepository:
    """PostgreSQL transaction adapter for the ArtifactWriter port.

    All writes occur after the job row is locked. Any failed statement raises
    inside `conn.transaction()`, which makes PostgreSQL roll back every earlier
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


def _sha256_text(value: str) -> str:
    return f"sha256:{hashlib.sha256(value.encode('utf-8')).hexdigest()}"


__all__ = [
    "ArtifactStateError",
    "ArtifactValidationError",
    "ArtifactWriter",
    "ArtifactWriterRepository",
    "ReportCompletionNotifier",
    "AsyncpgArtifactWriterRepository",
    "ReportContributionTag",
    "ValidatedReport",
]
