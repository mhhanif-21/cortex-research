"""Production handler for inactivity selection and deferred summary delivery."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo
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
    def __init__(
        self,
        pool_provider: Callable[[], Awaitable[object]],
        *,
        selector_factory: Callable[[object, object], object] | None = None,
        scorer_factory: Callable[[object], object] | None = None,
        transport_factory: Callable[[], object] | None = None,
    ) -> None:
        self._pool_provider = pool_provider
        self._selector_factory = selector_factory
        self._scorer_factory = scorer_factory
        self._transport_factory = transport_factory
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
                await self._schedule_next_inactivity(job)
            finally:
                router.release_job(job)
            return JobOutcome.SUCCEEDED
        except InactivityGenerationStateError:
            return JobOutcome.FAILED
        except Exception:
            return JobOutcome.RETRYABLE

    async def _schedule_next_inactivity(self, job: Job) -> None:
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
            tomorrow_inactivity_utc = (tomorrow_fetch_dt - timedelta(minutes=15)).astimezone(timezone.utc)
            await conn.execute(
                """
                INSERT INTO job_queue (
                    job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
                    payload_ref, contract_version, status, priority, next_attempt_at,
                    correlation_id, created_at, updated_at, version
                ) VALUES (
                    $1, $2, $3, 'inactivity_autonomous_generation', $4, 'v1',
                    $5, 'core.v1', 'queued', 0, $6,
                    $7, now(), now(), 1
                )
                ON CONFLICT (user_id, job_type, business_key, idempotency_key)
                DO UPDATE SET
                    next_attempt_at = EXCLUDED.next_attempt_at,
                    updated_at = now(),
                    version = job_queue.version + 1
                WHERE job_queue.status = 'queued'
                """,
                uuid4(),
                job.tenant_id,
                job.user_id,
                f"inactivity_autonomous_generation:{tomorrow_date.isoformat()}",
                f"postgres://inactivity_autonomous_generation/{tomorrow_date.isoformat()}",
                tomorrow_inactivity_utc,
                job.correlation_id,
            )

    async def _components(self) -> tuple[AsyncpgInactivityRepository, InactivityGenerationService, GeminiRouteRouter]:
        if self._service is None or self._repository is None or self._router is None:
            pool = await self._pool_provider()
            router = GeminiRouteRouter(
                resolver=AsyncpgModelRouteResolver(pool), ledger=AsyncpgLlmRouteLedger(pool),
                transport=(self._transport_factory or configured_gemini_stage_transport)(),
                api_key=os.getenv("GEMINI_API_KEY", ""),
                live_approved=(
                    os.getenv("PROVIDER_MODE", "").strip().casefold() == "gemini"
                    and os.getenv("GEMINI_INACTIVITY_SELECTION_ENABLED", "").strip().casefold() == "true"
                ),
                budget=ProviderRequestBudget(_read_positive_int("LLM_MAX_CALLS_PER_RUN", DEFAULT_PROVIDER_REQUEST_CAP)),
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


def _read_positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


__all__ = ["InactivityGenerationJobHandler"]
