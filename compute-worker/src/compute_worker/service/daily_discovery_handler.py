"""Handler antrean untuk job fetch harian dan rank kandidat produksi."""

from __future__ import annotations

import logging
import os
from collections.abc import Awaitable, Callable

from compute_worker.domain.arxiv import ArxivError
from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter
from compute_worker.service.daily_discovery import (
    AsyncpgDailyDiscoveryRepository,
    DailyDiscoveryService,
    DailyDiscoveryStateError,
)
from compute_worker.service.daily_ranking import GeminiDailyRanker
from compute_worker.service.gemini_route_router import (
    GeminiRouteRouter,
    build_gemini_route_router,
    gemini_provider_mode_selected,
)
from compute_worker.service.personalization_reranking import PersonalizedDailyRanker
from compute_worker.service.personalization_scoring import PersonalizationScoringService


class DailyDiscoveryJobHandler(JobHandler):
    """Production-only composition: asyncpg + live Arxiv + persisted Gemini route."""

    def __init__(
        self,
        pool_provider: Callable[[], Awaitable[object]],
        *,
        arxiv_factory: Callable[[], object] | None = None,
        ranker_factory: Callable[[object, object], object] | None = None,
        scorer_factory: Callable[[object], object] | None = None,
        transport_factory: Callable[[], object] | None = None,
    ) -> None:
        """Mengikat pool_provider, arxiv_factory, ranker_factory, scorer_factory, transport_factory untuk operasi DailyDiscoveryJobHandler."""
        self._pool_provider = pool_provider
        self._arxiv_factory = arxiv_factory
        self._ranker_factory = ranker_factory
        self._scorer_factory = scorer_factory
        self._transport_factory = transport_factory
        self._service: DailyDiscoveryService | None = None
        self._router: GeminiRouteRouter | None = None

    async def handle(self, job: Job, context: JobContext) -> JobOutcome:
        """Menangani job penemuan harian untuk tahap fetch dan ranking."""
        try:
            service, router = await self._components()
            if job.type == "daily_fetch":
                await service.fetch(job)
                return JobOutcome.SUCCEEDED
            if job.type != "rank_candidates":
                return JobOutcome.FAILED
            await router.prepare_job(job)
            try:
                await service.rank(job)
            finally:
                router.release_job(job)
            return JobOutcome.SUCCEEDED
        except ArxivError as exc:
            logging.exception("Daily discovery ArxivError for job %s: %s", job.job_id, exc)
            return JobOutcome.RETRYABLE if exc.retryable else JobOutcome.FAILED
        except DailyDiscoveryStateError as exc:
            logging.exception("Daily discovery state error for job %s: %s", job.job_id, exc)
            return JobOutcome.FAILED
        except Exception as exc:
            # Provider/database failure details are redacted; queue policy owns retries.
            logging.exception("Daily discovery unexpected error for job %s: %s", job.job_id, exc)
            return JobOutcome.RETRYABLE

    async def _components(self) -> tuple[DailyDiscoveryService, GeminiRouteRouter]:
        """Mengambil atau menyusun dependensi handler yang dipakai oleh satu eksekusi job."""
        if self._service is None or self._router is None:
            pool = await self._pool_provider()
            router = build_gemini_route_router(
                pool,
                transport_factory=self._transport_factory,
                live_approved=(
                    gemini_provider_mode_selected()
                    and os.getenv("GEMINI_DAILY_RANKING_ENABLED", "").strip().casefold() == "true"
                ),
            )
            self._router = router
            scorer = (self._scorer_factory or PersonalizationScoringService.production)(pool)
            ranker = (
                self._ranker_factory(scorer, router)
                if self._ranker_factory is not None
                else PersonalizedDailyRanker(scorer=scorer, fallback=GeminiDailyRanker(router))
            )
            self._service = DailyDiscoveryService(
                repository=AsyncpgDailyDiscoveryRepository(pool),
                arxiv=(self._arxiv_factory or ArxivLiveAdapter)(),
                ranker=ranker,
            )
        return self._service, self._router


__all__ = ["DailyDiscoveryJobHandler"]
