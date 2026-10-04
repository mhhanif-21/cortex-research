"""Atomic publication boundary for the ``html_single_paper_v2`` pipeline.

Only a fully rendered, quality-passing v2 result reaches this writer.  The
PostgreSQL adapter commits the legacy-readable report row and every private
versioned artifact in one transaction, or publishes nothing.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.service.v2_report_models import (
    PrivateReportAsset,
    PrivateReportAssetStore,
    V2ArtifactStateError,
    V2ArtifactValidationError,
    V2ReportPublication,
    _normalized_paper_payload,
    _sha256,
    _sha256_bytes,
)
from compute_worker.service.v2_report_repository import (
    AsyncpgV2ArtifactWriterRepository,
    V2ArtifactWriterRepository,
    _sha256_json,
)


class V2ReportCompletionNotifier(Protocol):
    """Post-commit boundary for a v2 completion notification."""

    async def notify_report_complete(
        self, publication: V2ReportPublication, job: Job
    ) -> object:
        """Persist/deliver the event without owning the report transaction."""


class V2ArtifactWriter:
    """Validate and delegate one durable v2 publication."""

    def __init__(
        self,
        repository: V2ArtifactWriterRepository,
        worker_id: str,
        report_notifier: V2ReportCompletionNotifier | None = None,
        asset_store: PrivateReportAssetStore | None = None,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id is required")
        self._repository = repository
        self._worker_id = worker_id
        self._report_notifier = report_notifier
        self._asset_store = asset_store

    async def persist_result(
        self,
        publication: V2ReportPublication,
        job: Job,
        *,
        now: datetime | None = None,
    ) -> JobOutcome:
        if publication.job_id != job.id:
            raise V2ArtifactValidationError("publication job_id does not match job")
        if publication.tenant_id != job.tenant_id or publication.user_id != job.user_id:
            raise V2ArtifactValidationError("publication scope does not match job")
        publication.validate()
        assets = publication.private_assets()
        if assets and self._asset_store is None:
            raise V2ArtifactValidationError("private report asset store is required")
        if assets:
            assert self._asset_store is not None
            await self._asset_store.put_assets(assets)
        try:
            outcome = await self._repository.persist_success(
                publication, job, self._worker_id, now or datetime.now(timezone.utc)
            )
        except Exception:
            if assets and self._asset_store is not None:
                await self._asset_store.delete_assets(assets)
            raise
        if outcome == JobOutcome.SUCCEEDED and self._report_notifier:
            try:
                await self._report_notifier.notify_report_complete(publication, job)
            except Exception:
                # The report transaction has already committed.  Notification
                # failure must not cause a duplicate report attempt.
                import logging

                logging.getLogger(__name__).warning(
                    "V2 report completion notification failed after commit",
                    extra={"job_id": str(job.id)},
                )
        return outcome


__all__ = [
    "AsyncpgV2ArtifactWriterRepository",
    "PrivateReportAsset",
    "PrivateReportAssetStore",
    "V2ArtifactStateError",
    "V2ArtifactValidationError",
    "V2ArtifactWriter",
    "V2ArtifactWriterRepository",
    "V2ReportCompletionNotifier",
    "V2ReportPublication",
]
