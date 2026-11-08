"""Pengelola sewa pekerjaan dan loop eksekusi terbatas."""

import logging
import asyncio
from datetime import datetime, timedelta, timezone
import os
import uuid
from typing import Optional, Protocol

from compute_worker.repository.job_repository import WorkerJobRepository
from compute_worker.domain.router import JobRouter, JobContext
from compute_worker.domain.job import JobOutcome, JobExecutionResult
from compute_worker.service.attempt_budget import SHUTDOWN_SECONDS, FINALIZATION_SECONDS, invocation_seconds, remaining_work_seconds
from compute_worker.repository.job_retry_policy import get_attempt_timeout_minutes

from compute_worker.service.structured_logging import safe_exception_fields

logger = logging.getLogger(__name__)


def _studio_standby_seconds() -> float:
    """Menentukan durasi siaga interaktif worker setelah menangani job Studio di production."""
    raw = os.getenv("STUDIO_STANDBY_SECONDS", "").strip()
    if raw:
        try:
            return max(0.0, min(300.0, float(raw)))
        except ValueError:
            return 0.0
    if os.getenv("WORKER_RUNTIME_MODE", "").strip().casefold() == "production":
        return 120.0
    return 0.0


class ReportFailureNotifier(Protocol):
    """Post-commit hook for terminal report-failure notifications."""

    async def notify_report_failed(self, job):
        """Persist/deliver a failure event without changing job outcome."""

class LeaseManager:
    """Pengelola sewa job worker beserta klaim dan pelepasan antrean."""
    def __init__(
        self,
        repository: WorkerJobRepository,
        router: JobRouter,
        worker_id: str,
        report_notifier: Optional[ReportFailureNotifier] = None,
        invocation_deadline: datetime | None = None,
    ):
        """Mengikat repository, router, worker_id, report_notifier, invocation_deadline untuk operasi LeaseManager."""
        self.repository = repository
        self.router = router
        self.worker_id = worker_id
        self.report_notifier = report_notifier
        self.invocation_deadline = invocation_deadline

    async def execute_bounded_loop(self, max_jobs: int = 5) -> int:
        """Memproses paling banyak max_jobs dalam invocation agar loop worker dan konsumsi kuota tetap berbatas."""
        processed_count = 0
        invocation_end = self.invocation_deadline or datetime.now(timezone.utc) + timedelta(seconds=invocation_seconds())
        
        # 1. Reclaim any expired leases first (housekeeping)
        try:
            reclaimed = await self.repository.reclaim_expired(datetime.now(timezone.utc))
            if reclaimed > 0:
                logger.info(f"Reclaimed {reclaimed} expired jobs")
        except Exception:
            logger.error(
                "Error reclaiming expired jobs",
                extra={"error_category": "reclaim_failure"},
            )

        # 2. Process up to max_jobs (with optional interactive standby for Format Studio in production)
        standby_seconds = _studio_standby_seconds()
        studio_active = False
        attempt_index = 0
        while attempt_index < (max(max_jobs, 25) if (studio_active and standby_seconds > 0 and max_jobs > 0) else max_jobs):
            attempt_index += 1
            job = None
            try:
                required_seconds = get_attempt_timeout_minutes() * 60 + SHUTDOWN_SECONDS
                job = await self._claim_with_standby(
                    invocation_end,
                    required_seconds,
                    standby_seconds if studio_active else 0.0,
                )

                if not job:
                    # No more claimable jobs
                    break
                if job.type == "format_studio":
                    studio_active = True
                
                # Buat JobContext untuk attempt ini.
                # Deadline = 30 menit sesuai FR-GEN-018 dan IC-JOB-001.
                context = JobContext(
                    worker_id=self.worker_id,
                    correlation_id=job.correlation_id or uuid.uuid4(),
                    deadline=job.lease_expires_at,
                )

                # Eksekusi job via router dengan context
                try:
                    async with asyncio.timeout(remaining_work_seconds(context)):
                        result = await self.router.route_and_handle(job, context)
                except TimeoutError:
                    result = JobExecutionResult.retryable_failure("DEADLINE_EXCEEDED")
                
                # Mark as complete (atomically records completion, safe failure_code and events)
                if isinstance(result, JobExecutionResult):
                    outcome = result.outcome
                    error_reason = result.failure_code or result.error_reason
                else:
                    outcome = result
                    error_reason = "Handler returned FAILED outcome" if outcome == JobOutcome.FAILED else None

                completed = await self._complete(job, outcome, error_reason)
                logger.info(
                    "Job execution outcome recorded",
                    extra={
                        "job_id": str(job.id),
                        "job_type": job.type,
                        "outcome": outcome.value,
                        "failure_code": error_reason,
                        "attempt_count": job.attempt_count,
                        "correlation_id": str(job.correlation_id),
                    },
                )
                if completed and outcome == JobOutcome.FAILED:
                    await self._notify_report_failure(job)
                
                processed_count += 1
                
            except asyncio.CancelledError:
                if job:
                    await asyncio.shield(self._complete(job, JobOutcome.RETRYABLE, "WORKER_CANCELLED"))
                raise
            except Exception as error:
                logger.error(
                    "Exception during bounded loop execution",
                    extra={
                        "job_id": str(job.id) if job else "unknown",
                        "error_category": "worker_exception",
                        "job_type": job.type if job else "unknown",
                        "correlation_id": str(job.correlation_id) if job else "unknown",
                        **safe_exception_fields(error),
                    },
                )
                if job:
                    try:
                        completed = await self._complete(
                            job,
                            JobOutcome.FAILED,
                            "worker_exception",
                        )
                        if completed:
                            await self._notify_report_failure(job)
                        processed_count += 1
                    except Exception:
                        logger.critical(
                            "Failed to record failure state",
                            extra={
                                "job_id": str(job.id),
                                "error_category": "completion_recording_failure",
                            },
                        )
                # We could continue or break on unexpected error. We continue to try the next job.

        return processed_count

    async def _claim_with_standby(
        self,
        invocation_end: datetime,
        required_seconds: float,
        standby_seconds: float,
    ):
        """Mengklaim job berikutnya atau menunggu sejenak selama jendela siaga Studio aktif."""
        now = datetime.now(timezone.utc)
        if (invocation_end - now).total_seconds() < required_seconds:
            logger.info("Invocation budget exhausted before claim")
            return None
        job = await self.repository.claim_next(self.worker_id, now)
        if job or standby_seconds <= 0:
            return job
        standby_deadline = min(
            now + timedelta(seconds=standby_seconds),
            invocation_end - timedelta(seconds=required_seconds),
        )
        while datetime.now(timezone.utc) < standby_deadline:
            await asyncio.sleep(0.25)
            now = datetime.now(timezone.utc)
            if (invocation_end - now).total_seconds() < required_seconds:
                break
            job = await self.repository.claim_next(self.worker_id, now)
            if job:
                return job
        return None

    async def _complete(self, job, outcome, error_reason) -> bool:
        """Membatasi penulisan hasil pada cadangan finalisasi dan sisa lease yang sah."""
        remaining = (job.lease_expires_at - datetime.now(timezone.utc)).total_seconds()
        if remaining <= 0:
            return False
        return await asyncio.wait_for(
            self.repository.complete_atomically(job, outcome, error_reason),
            timeout=min(FINALIZATION_SECONDS, remaining),
        )

    async def _notify_report_failure(self, job) -> None:
        """Notify only report jobs and isolate notification failures after commit."""
        if not self.report_notifier or job.type not in {
            "report_generation",
            "generate_report",
            "report_generation_v2",
        }:
            return
        try:
            await self.report_notifier.notify_report_failed(job)
        except Exception:
            # Failure state is already durable; do not re-enter job completion
            # or replace the original error with a notification/provider error.
            logger.warning(
                "Report failure notification failed after commit",
                extra={"job_id": str(job.id)},
            )
