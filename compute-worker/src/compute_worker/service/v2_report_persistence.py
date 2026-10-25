"""Batas publikasi atomik untuk pipeline html_single_paper_v2."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Protocol

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.service.v2_report_models import (
    PrivateReportAsset,
    PrivateReportAssetStore,
    V2ArtifactStateError,
    V2ArtifactValidationError,
    V2ReportPublication,
)
from compute_worker.service.v2_report_repository import (
    AsyncpgV2ArtifactWriterRepository,
    V2ArtifactWriterRepository,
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
        """Mengikat repository, worker_id, report_notifier, asset_store untuk operasi V2ArtifactWriter."""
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
        """Menulis hasil publikasi laporan v2 melalui penulis artefak."""
        if publication.job_id != job.id:
            raise V2ArtifactValidationError("publication job_id does not match job")
        if publication.tenant_id != job.tenant_id or publication.user_id != job.user_id:
            raise V2ArtifactValidationError("publication scope does not match job")
        publication.validate()
        assets = publication.private_assets()
        try:
            if assets:
                if self._asset_store is None:
                    raise V2ArtifactValidationError("private report asset store is required")
                await self._asset_store.put_assets(assets)
            outcome = await self._repository.persist_success(
                publication, job, self._worker_id, now or datetime.now(timezone.utc)
            )
        except BaseException:
            if assets and self._asset_store is not None:
                try:
                    await asyncio.shield(asyncio.wait_for(self._cleanup_assets(assets), timeout=10))
                except Exception:
                    logging.getLogger(__name__).warning("Private asset cleanup deferred", extra={"job_id": str(job.id)})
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

    async def _cleanup_assets(self, assets) -> None:
        """Membersihkan upload attempt ini sesudah memastikan tidak ada manifest committed."""
        uncommitted = await self._repository.uncommitted_assets(assets)
        if uncommitted:
            await self._asset_store.delete_assets(uncommitted)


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
