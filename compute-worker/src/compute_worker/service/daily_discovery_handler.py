"""Queue handlers for the production daily-fetch and rank-candidates jobs."""

from __future__ import annotations

import logging
import os
from collections.abc import Awaitable, Callable

from compute_worker.domain.arxiv import ArxivError
from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter
from compute_worker.integration.gemini_stage_transport import configured_gemini_stage_transport
from compute_worker.service.daily_discovery import (
    AsyncpgDailyDiscoveryRepository,
    DailyDiscoveryService,
    DailyDiscoveryStateError,
)
from compute_worker.service.daily_ranking import GeminiDailyRanker
from compute_worker.service.gemini_route_router import (
    AsyncpgLlmRouteLedger,
    AsyncpgModelRouteResolver,
    GeminiRouteRouter,
)
from compute_worker.service.gemini_stage_fallback import (
    DEFAULT_PROVIDER_REQUEST_CAP,
    ProviderRequestBudget,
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
        self._pool_provider = pool_provider
        self._arxiv_factory = arxiv_factory
        self._ranker_factory = ranker_factory
        self._scorer_factory = scorer_factory
        self._transport_factory = transport_factory
        self._service: DailyDiscoveryService | None = None
        self._router: GeminiRouteRouter | None = None

    async def handle(self, job: Job, context: JobContext) -> JobOutcome:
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
        if self._service is None or self._router is None:
            pool = await self._pool_provider()
            router = GeminiRouteRouter(
                resolver=AsyncpgModelRouteResolver(pool), ledger=AsyncpgLlmRouteLedger(pool),
                transport=(self._transport_factory or configured_gemini_stage_transport)(),
                api_key=os.getenv("GEMINI_API_KEY", ""),
                live_approved=(
                    os.getenv("PROVIDER_MODE", "").strip().casefold() == "gemini"
                    and os.getenv("GEMINI_DAILY_RANKING_ENABLED", "").strip().casefold() == "true"
                ),
                budget=ProviderRequestBudget(_read_positive_int("LLM_MAX_CALLS_PER_RUN", DEFAULT_PROVIDER_REQUEST_CAP)),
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


def _read_positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


__all__ = ["DailyDiscoveryJobHandler"]
