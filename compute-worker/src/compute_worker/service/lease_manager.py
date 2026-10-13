"""Pengelola sewa pekerjaan dan loop eksekusi terbatas."""

import logging
from datetime import datetime, timedelta, timezone
import uuid
from typing import Optional, Protocol

from compute_worker.repository.job_repository import WorkerJobRepository
from compute_worker.domain.router import JobRouter, JobContext
from compute_worker.domain.job import JobOutcome, JobExecutionResult

logger = logging.getLogger(__name__)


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
    ):
        self.repository = repository
        self.router = router
        self.worker_id = worker_id
        self.report_notifier = report_notifier

    async def execute_bounded_loop(self, max_jobs: int = 5) -> int:
        """
        Runs a bounded execution loop to claim and process up to max_jobs jobs.
        Returns the number of jobs processed.
        We make it bounded to prevent unbound daemon loops and quota exhaustion.
        """
        processed_count = 0
        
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

        # 2. Process up to max_jobs
        for _ in range(max_jobs):
            job = None
            try:
                now = datetime.now(timezone.utc)
                job = await self.repository.claim_next(self.worker_id, now)
                
                if not job:
                    # No more claimable jobs
                    break
                
                # Buat JobContext untuk attempt ini.
                # Deadline = 30 menit sesuai FR-GEN-018 dan IC-JOB-001.
                context = JobContext(
                    worker_id=self.worker_id,
                    correlation_id=job.correlation_id or uuid.uuid4(),
                    deadline=now + timedelta(minutes=30),
                )

                # Eksekusi job via router dengan context
                result = await self.router.route_and_handle(job, context)
                
                # Mark as complete (atomically records completion, safe failure_code and events)
                if isinstance(result, JobExecutionResult):
                    outcome = result.outcome
                    error_reason = result.failure_code or result.error_reason
                else:
                    outcome = result
                    error_reason = "Handler returned FAILED outcome" if outcome == JobOutcome.FAILED else None

                await self.repository.complete_atomically(job, outcome, error_reason)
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
                if outcome == JobOutcome.FAILED:
                    await self._notify_report_failure(job)
                
                processed_count += 1
                
            except Exception:
                logger.error(
                    "Exception during bounded loop execution",
                    extra={
                        "job_id": str(job.id) if job else "unknown",
                        "error_category": "worker_exception",
                    },
                )
                if job:
                    try:
                        await self.repository.complete_atomically(
                            job,
                            JobOutcome.FAILED,
                            "worker_exception",
                        )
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
