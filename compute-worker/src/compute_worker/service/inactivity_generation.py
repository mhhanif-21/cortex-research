"""Pemilihan inactivity satu hari persisten dan pengantrean laporan otonom."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from persistence.report_admission import ReportQuotaExceeded

from compute_worker.domain.inactivity_generation import (
    InactivityRunResult,
    InactivitySelectionExecution,
)
from compute_worker.domain.job import Job
from compute_worker.service.inactivity_generation_repository import (
    AsyncpgInactivityRepository,
)
from compute_worker.service.inactivity_generation_support import (
    FINAL_RUN_STATUSES,
    JAKARTA,
    RUNNING,
    InactivityGenerationStateError,
    InactivitySelector,
)


class InactivityGenerationService:
    """Layanan orkestrasi generasi ringkasan inactivity harian."""
    def __init__(self, *, repository: AsyncpgInactivityRepository, selector: InactivitySelector) -> None:
        """Mengikat repository, selector untuk operasi InactivityGenerationService."""
        self._repository = repository
        self._selector = selector

    @staticmethod
    def prior_local_date(now: datetime | None = None) -> date:
        """Menghitung tanggal lokal sebelumnya sebagai target default inactivity."""
        value = now or datetime.now(timezone.utc)
        if value.tzinfo is None:
            raise ValueError("inactivity clock must be timezone-aware")
        return value.astimezone(JAKARTA).date() - timedelta(days=1)

    def resolve_target_date(self, job: Job, *, now: datetime | None = None) -> date:
        # The business_key and payload_ref encode the *scheduled execution date*
        # (tomorrow_date from daily_discovery.publish_ranked), which is always
        # one day after the daily list's local_date (the offer date).
        # We subtract 1 day to recover the actual offer date so that
        # load_context operates on the correct daily list.
        """Menentukan tanggal penawaran sebenarnya dari payload job inactivity."""
        if job.payload_ref and "inactivity_autonomous_generation/" in job.payload_ref:
            try:
                date_str = job.payload_ref.split("inactivity_autonomous_generation/")[-1].strip()
                return date.fromisoformat(date_str) - timedelta(days=1)
            except (ValueError, TypeError):
                pass
        if job.business_key and "inactivity_autonomous_generation:" in job.business_key:
            try:
                date_str = job.business_key.split("inactivity_autonomous_generation:")[-1].strip()
                return date.fromisoformat(date_str) - timedelta(days=1)
            except (ValueError, TypeError):
                pass
        return self.prior_local_date(now)

    async def generate(self, job: Job, *, now: datetime | None = None) -> InactivityRunResult:
        """Menjalankan generasi inactivity untuk job dan tanggal terlampaui."""
        local_date = self.resolve_target_date(job, now=now)
        run_id, status, owns_run = await self._repository.begin(job, local_date)
        if status in FINAL_RUN_STATUSES:
            return InactivityRunResult(local_date=local_date, selected_count=0, already_completed=True)
        if not owns_run:
            return InactivityRunResult(local_date=local_date, selected_count=0, in_progress=True)
        if status != RUNNING:
            raise InactivityGenerationStateError("inactivity run state is invalid")
        goal, signals, candidates, minimum, maximum = await self._repository.load_context(job, local_date)
        if not candidates:
            await self._repository.mark_empty(run_id, job)
            return InactivityRunResult(local_date=local_date, selected_count=0)
        try:
            selection = await self._selector.select(
                job=job, research_goal=goal, signals=signals, candidates=candidates,
                min_reports=minimum, max_reports=maximum,
            )
            if isinstance(selection, InactivitySelectionExecution):
                output = selection.output
                final_selector_candidate_ids = selection.final_selector_candidate_ids
                personalization_model_version = selection.personalization_model_version
            else:
                output = selection
                final_selector_candidate_ids = None
                personalization_model_version = None
            return await self._repository.publish(
                run_id=run_id, job=job, local_date=local_date, candidates=candidates,
                output=output, minimum=minimum, maximum=maximum,
                final_selector_candidate_ids=final_selector_candidate_ids,
                personalization_model_version=personalization_model_version,
            )
        except ReportQuotaExceeded as error:
            await self._repository.abandon(run_id, job)
            raise RuntimeError("Daily report capacity is unavailable") from error
        except InactivityGenerationStateError:
            await self._repository.abandon(run_id, job)
            raise
        except Exception as error:
            await self._repository.abandon(run_id, job)
            # Keluaran provider yang gagal validasi bersifat terminal, bukan retryable.
            if isinstance(error, ValueError):
                raise InactivityGenerationStateError("inactivity selection payload is invalid") from error
            raise


__all__ = [
    "AsyncpgInactivityRepository", "InactivityGenerationService", "InactivityGenerationStateError",
    "InactivitySelector",
]
