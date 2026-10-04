"""Atomic report outcome validation and persistence boundary.

The service accepts only output that already passed the quality gate.
The PostgreSQL adapter owns one transaction covering every user-visible report
side effect; a partial artifact must never be published as a successful job.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional, Protocol

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.service.artifact_writer_models import (
    ArtifactStateError,
    ArtifactValidationError,
    ReportContributionTag,
    ValidatedReport,
    _sha256_text,
)
from compute_worker.service.artifact_writer_repository import (
    ArtifactWriterRepository,
    AsyncpgArtifactWriterRepository,
)

logger = logging.getLogger(__name__)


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
                # The report transaction has already committed. Notification
                # persistence/provider errors must not turn a durable success
                # into a retryable job or create duplicate report artifacts.
                logger.warning(
                    "Report completion notification failed after commit",
                    extra={"job_id": str(job.id)},
                )
        return result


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
