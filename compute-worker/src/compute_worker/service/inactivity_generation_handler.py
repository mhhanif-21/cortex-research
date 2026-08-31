"""Production handler for inactivity selection and deferred summary delivery."""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.integration.gemini_stage_transport import configured_gemini_stage_transport
from compute_worker.service.gemini_route_router import AsyncpgLlmRouteLedger, AsyncpgModelRouteResolver, GeminiRouteRouter
from compute_worker.service.gemini_stage_fallback import DEFAULT_PROVIDER_REQUEST_CAP, ProviderRequestBudget
from compute_worker.service.inactivity_generation import AsyncpgInactivityRepository, InactivityGenerationService, InactivityGenerationStateError
from compute_worker.service.inactivity_selection import GeminiInactivitySelector
from compute_worker.service.personalization_reranking import PersonalizedInactivitySelector
from compute_worker.service.personalization_scoring import PersonalizationScoringService


class InactivityGenerationJobHandler(JobHandler):
    def __init__(self, pool_provider: Callable[[], Awaitable[object]]) -> None:
        self._pool_provider = pool_provider
        self._repository: AsyncpgInactivityRepository | None = None
        self._service: InactivityGenerationService | None = None
        self._router: GeminiRouteRouter | None = None

    async def handle(self, job: Job, context: JobContext) -> JobOutcome:
        try:
            repository, service, router = await self._components()
            if job.type == "inactivity_summary":
                complete = await repository.persist_summary(job)
                return JobOutcome.SUCCEEDED if complete else JobOutcome.RETRYABLE
            if job.type != "inactivity_autonomous_generation":
                return JobOutcome.FAILED
            await router.prepare_job(job)
            try:
                await service.generate(job)
            finally:
                router.release_job(job)
            return JobOutcome.SUCCEEDED
        except InactivityGenerationStateError:
            return JobOutcome.FAILED
        except Exception:
            return JobOutcome.RETRYABLE

    async def _components(self) -> tuple[AsyncpgInactivityRepository, InactivityGenerationService, GeminiRouteRouter]:
        if self._service is None or self._repository is None or self._router is None:
            pool = await self._pool_provider()
            router = GeminiRouteRouter(
                resolver=AsyncpgModelRouteResolver(pool), ledger=AsyncpgLlmRouteLedger(pool),
                transport=configured_gemini_stage_transport(), api_key=os.getenv("GEMINI_API_KEY", ""),
                live_approved=(
                    os.getenv("PROVIDER_MODE", "").strip().casefold() == "gemini"
                    and os.getenv("GEMINI_INACTIVITY_SELECTION_ENABLED", "").strip().casefold() == "true"
                ),
                budget=ProviderRequestBudget(_read_positive_int("LLM_MAX_CALLS_PER_RUN", DEFAULT_PROVIDER_REQUEST_CAP)),
            )
            repository = AsyncpgInactivityRepository(pool)
            scorer = PersonalizationScoringService.production(pool)
            self._repository = repository
            self._router = router
            self._service = InactivityGenerationService(
                repository=repository,
                selector=PersonalizedInactivitySelector(
                    scorer=scorer,
                    final_selector=GeminiInactivitySelector(router),
                ),
            )
        return self._repository, self._service, self._router


def _read_positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


__all__ = ["InactivityGenerationJobHandler"]
