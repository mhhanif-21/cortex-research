import asyncio
import logging
from datetime import datetime, timezone
import uuid
from typing import Optional

from compute_worker.repository.job_repository import WorkerJobRepository
from compute_worker.domain.router import JobRouter
from compute_worker.domain.job import JobOutcome

logger = logging.getLogger(__name__)

class LeaseManager:
    def __init__(self, repository: WorkerJobRepository, router: JobRouter, worker_id: str):
        self.repository = repository
        self.router = router
        self.worker_id = worker_id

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
        except Exception as e:
            logger.error(f"Error reclaiming expired jobs: {e}")

        # 2. Process up to max_jobs
        for _ in range(max_jobs):
            job = None
            try:
                now = datetime.now(timezone.utc)
                job = await self.repository.claim_next(self.worker_id, now)
                
                if not job:
                    # No more claimable jobs
                    break
                
                # Execute job via router
                # In a more advanced implementation, we would spawn a background asyncio task
                # to periodically call self.repository.renew_lease(job.id, new_expiry)
                # while the handler runs. For now, we assume handler runs within the 35 min lease.
                outcome = await self.router.route_and_handle(job)
                
                # Mark as complete (atomically records completion and events)
                error_reason = "Handler returned FAILED outcome" if outcome == JobOutcome.FAILED else None
                await self.repository.complete_atomically(job, outcome, error_reason)
                
                processed_count += 1
                
            except Exception as e:
                logger.exception(f"Exception during bounded loop execution for job {job.id if job else 'unknown'}: {e}")
                if job:
                    try:
                        await self.repository.complete_atomically(job, JobOutcome.FAILED, str(e))
                        processed_count += 1
                    except Exception as fatal_e:
                        logger.critical(f"Failed to record failure state for job {job.id}: {fatal_e}")
                # We could continue or break on unexpected error. We continue to try the next job.

        return processed_count
