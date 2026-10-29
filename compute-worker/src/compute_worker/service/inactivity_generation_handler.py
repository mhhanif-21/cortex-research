"""Handler produksi untuk pemilihan inactivity dan pengiriman ringkasan tertunda."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import os
import logging
from compute_worker.service.structured_logging import safe_exception_fields
from collections.abc import Awaitable, Callable

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.repository.job_enqueue import enqueue_job
from compute_worker.service.gemini_route_router import (
    GeminiRouteRouter,
    build_gemini_route_router,
    gemini_provider_mode_selected,
)
from compute_worker.service.inactivity_generation import AsyncpgInactivityRepository, InactivityGenerationService, InactivityGenerationStateError
from compute_worker.service.inactivity_selection import GeminiInactivitySelector
from compute_worker.service.personalization_reranking import PersonalizedInactivitySelector
from compute_worker.service.personalization_scoring import PersonalizationScoringService


class InactivityGenerationJobHandler(JobHandler):
    """Handler job untuk alur generasi inactivity."""
    def __init__(
        self,
        pool_provider: Callable[[], Awaitable[object]],
        *,
        selector_factory: Callable[[object, object], object] | None = None,
        scorer_factory: Callable[[object], object] | None = None,
        transport_factory: Callable[[], object] | None = None,
    ) -> None:
        """Mengikat pool_provider, selector_factory, scorer_factory, transport_factory untuk operasi InactivityGenerationJobHandler."""
        self._pool_provider = pool_provider
        self._selector_factory = selector_factory
        self._scorer_factory = scorer_factory
        self._transport_factory = transport_factory
        self._repository: AsyncpgInactivityRepository | None = None
        self._service: InactivityGenerationService | None = None
        self._router: GeminiRouteRouter | None = None

    async def handle(self, job: Job, context: JobContext) -> JobOutcome:
        """Menangani job generasi inactivity untuk pemilihan dan ringkasan."""
        try:
            repository, service, router = await self._components()
            if job.type == "inactivity_summary":
                complete = await repository.persist_summary(job)
                return JobOutcome.SUCCEEDED if complete else JobOutcome.RETRYABLE
            if job.type != "inactivity_autonomous_generation":
                return JobOutcome.FAILED
            local_date = service.resolve_target_date(job)
            deadline = await repository.selection_deadline(job, local_date)
            if deadline is None:
                await self._schedule_next_inactivity(job)
                return JobOutcome.SUCCEEDED
            if deadline > datetime.now(timezone.utc):
                await repository.defer_selection(job, local_date, deadline)
                await self._schedule_next_inactivity(job)
                return JobOutcome.SUCCEEDED
            await router.prepare_job(job)
            try:
                await service.generate(job)
                await self._schedule_next_inactivity(job)
            finally:
                router.release_job(job)
            return JobOutcome.SUCCEEDED
        except InactivityGenerationStateError as error:
            self._log_failure(job, error)
            return JobOutcome.FAILED
        except Exception as error:
            self._log_failure(job, error)
            return JobOutcome.RETRYABLE

    def _log_failure(self, job: Job, error: Exception) -> None:
        """Mencatat lokasi kegagalan inactivity tanpa menyertakan input atau rahasia."""
        logging.getLogger(__name__).error("Inactivity execution failed", extra={
            "job_id": str(job.id), "job_type": job.type,
            "correlation_id": str(job.correlation_id),
            **safe_exception_fields(error),
        })

    async def _schedule_next_inactivity(self, job: Job) -> None:
        """Mengantre jadwal inactivity berikutnya berdasarkan tanggal dan zona waktu akun."""
        pool = await self._pool_provider()
        async with pool.acquire() as conn:
            settings_row = await conn.fetchrow(
                "SELECT timezone, fetch_time FROM user_settings WHERE tenant_id = $1 AND user_id = $2",
                job.tenant_id, job.user_id,
            )
            tz_name = settings_row["timezone"] if settings_row and settings_row["timezone"] else "Asia/Jakarta"
            try:
                tz = ZoneInfo(tz_name)
            except Exception:
                tz = ZoneInfo("Asia/Jakarta")
            fetch_time = settings_row["fetch_time"] if settings_row and settings_row["fetch_time"] is not None else time(6, 0)
            local_now = datetime.now(timezone.utc).astimezone(tz)
            tomorrow_date = local_now.date() + timedelta(days=1)
            tomorrow_fetch_dt = datetime.combine(tomorrow_date, fetch_time, tzinfo=tz)
            tomorrow_inactivity_utc = tomorrow_fetch_dt.astimezone(timezone.utc)
            await enqueue_job(
                conn,
                tenant_id=job.tenant_id,
                user_id=job.user_id,
                job_type="inactivity_autonomous_generation",
                business_key=f"inactivity_autonomous_generation:{tomorrow_date.isoformat()}",
                payload_ref=f"postgres://inactivity_autonomous_generation/{tomorrow_date.isoformat()}",
                next_attempt_at=tomorrow_inactivity_utc,
                correlation_id=job.correlation_id,
                conflict="reschedule",
            )

    async def _components(self) -> tuple[AsyncpgInactivityRepository, InactivityGenerationService, GeminiRouteRouter]:
        """Mengambil atau menyusun dependensi handler yang dipakai oleh satu eksekusi job."""
        if self._service is None or self._repository is None or self._router is None:
            pool = await self._pool_provider()
            router = build_gemini_route_router(
                pool,
                transport_factory=self._transport_factory,
                live_approved=(
                    gemini_provider_mode_selected()
                    and os.getenv("GEMINI_INACTIVITY_SELECTION_ENABLED", "").strip().casefold() == "true"
                ),
            )
            repository = AsyncpgInactivityRepository(pool)
            scorer = (self._scorer_factory or PersonalizationScoringService.production)(pool)
            selector = (
                self._selector_factory(scorer, router)
                if self._selector_factory is not None
                else PersonalizedInactivitySelector(
                    scorer=scorer,
                    final_selector=GeminiInactivitySelector(router),
                )
            )
            self._repository = repository
            self._router = router
            self._service = InactivityGenerationService(repository=repository, selector=selector)
        return self._repository, self._service, self._router


__all__ = ["InactivityGenerationJobHandler"]
