"""Resolusi rute model persisten untuk setiap kemampuan Gemini."""

from __future__ import annotations

import json
import asyncio
import logging
import os
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Mapping
from uuid import UUID, uuid4

from contracts.api.v1.model_routes import (
    GEMINI_MODEL_IDS,
    MODEL_ROUTE_KEYS,
)
from contracts.report_pipeline_v2 import PipelineStage, ProviderAttemptArtifact
from compute_worker.domain.job import Job
from compute_worker.integration.gemini_stage_transport import configured_gemini_stage_transport
from compute_worker.service.gemini_stage_fallback import (
    DEFAULT_MAX_INPUT_CHARACTERS,
    DEFAULT_PROVIDER_REQUEST_CAP,
    GeminiStageFallbackClient,
    GeminiStageCancelledError,
    GeminiStageTransport,
    ProviderRequestBudget,
    StageInvocationResult,
)
from compute_worker.service.runtime_settings import read_positive_int


REPORT_STAGE_ROUTE_KEYS: dict[PipelineStage, str] = {
    "1a_content_plan": "report.content_plan",
    "1b_structure_plan": "report.structure_plan",
    "3_write": "report.write",
    "4_evaluate": "report.evaluate",
    "4b_repair": "report.repair",
    "5_signal": "report.signal",
}

FORMAT_GENERATION_STAGES: tuple[PipelineStage, ...] = (
    "format_outline",
    "format_prose",
    "format_aspect_lines",
    "format_note",
    "format_number_rows",
    "format_number_sections",
    "format_number_rules",
    "format_review_claims",
    "format_review_answers",
    "format_review_sections",
)

FORMAT_STAGE_ROUTE_KEYS: dict[PipelineStage, str] = {
    **{stage: "report.write" for stage in FORMAT_GENERATION_STAGES},
    "format_verify": "report.evaluate",
}
DAILY_STAGE_ROUTE_KEYS: dict[PipelineStage, str] = {"daily_ranking": "daily.ranking"}
INACTIVITY_STAGE_ROUTE_KEYS: dict[PipelineStage, str] = {
    "inactivity_final_selection": "inactivity.final_selection"
}
_CURRENT_JOB_ID: ContextVar[UUID | None] = ContextVar("f134_model_route_job_id", default=None)
CANCELLATION_LEDGER_TIMEOUT_SECONDS = 5.0


@dataclass(frozen=True)
class ModelRouteSnapshot:
    """The versioned allowlisted order that a logical job must keep using."""

    route_key: str
    model_order: tuple[str, str, str, str]
    version: int


class AsyncpgModelRouteResolver:
    """Load complete persisted route tables with a bounded per-owner cache."""

    def __init__(self, pool: Any, *, ttl_seconds: float = 30.0) -> None:
        """Mengikat pool, ttl_seconds untuk operasi AsyncpgModelRouteResolver."""
        if ttl_seconds <= 0:
            raise ValueError("model route cache TTL must be positive")
        self._pool = pool
        self._ttl_seconds = ttl_seconds
        self._cache: dict[tuple[UUID, UUID], tuple[float, tuple[ModelRouteSnapshot, ...]]] = {}

    async def snapshot_for(self, tenant_id: UUID, user_id: UUID) -> tuple[ModelRouteSnapshot, ...]:
        """Mengambil snapshot rute model pengguna dengan cache berjangka waktu."""
        key = (tenant_id, user_id)
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < self._ttl_seconds:
            return cached[1]
        rows = await self._pool.fetch(
            """SELECT route_key, models, version FROM model_routes
               WHERE tenant_id=$1 AND user_id=$2 ORDER BY route_key""",
            tenant_id, user_id,
        )
        by_key = {str(row["route_key"]): row for row in rows}
        if set(by_key) != set(MODEL_ROUTE_KEYS):
            raise RuntimeError("model route configuration is missing or incomplete")
        snapshot = tuple(
            ModelRouteSnapshot(
                route_key=route_key,
                model_order=_validated_models(by_key[route_key]["models"]),
                version=int(by_key[route_key]["version"]),
            )
            for route_key in MODEL_ROUTE_KEYS
        )
        self._cache[key] = (time.monotonic(), snapshot)
        return snapshot


class AsyncpgLlmRouteLedger:
    """Append redacted attempt and quota metadata after each logical call."""

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgLlmRouteLedger."""
        self._pool = pool

    async def record_attempts(
        self,
        *,
        job: Job,
        snapshot: ModelRouteSnapshot,
        attempts: tuple[ProviderAttemptArtifact, ...],
    ) -> None:
        """Mencatat percobaan pemanggilan provider ke ledger rute LLM."""
        if not attempts:
            return
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                logical_call_id = uuid4()
                await connection.executemany(
                    """INSERT INTO llm_call_log(
                        id,tenant_id,user_id,job_id,route_key,route_version,call_id,parent_call_id,
                        attempt,provider,model,status,failure_kind,schema_result,latency_ms,input_hash,
                        output_hash,cost_units
                    ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,'gemini',$10,$11,$12,$13,$14,NULL,$15,1)""",
                    [
                        (
                            uuid4(), job.tenant_id, job.user_id, job.id, snapshot.route_key,
                            snapshot.version, logical_call_id, None, attempt.request_number, attempt.model,
                            attempt.status, attempt.failure_kind, attempt.schema_result,
                            attempt.latency_ms, attempt.output_hash,
                        )
                        for attempt in attempts
                    ],
                )
                await connection.execute(
                    """INSERT INTO quota_usage_log(id,tenant_id,user_id,capability,provider,period_start,units,correlation_id)
                       VALUES($1,$2,$3,$4,'gemini',CURRENT_DATE,$5,$6)""",
                    uuid4(), job.tenant_id, job.user_id, snapshot.route_key, len(attempts), job.correlation_id,
                )


class GeminiRouteRouter:
    """Common router for all twelve route keys and report-stage adaptation."""

    def __init__(
        self,
        *,
        resolver: AsyncpgModelRouteResolver,
        ledger: AsyncpgLlmRouteLedger,
        transport: GeminiStageTransport,
        api_key: str,
        live_approved: bool,
        budget: ProviderRequestBudget,
        max_input_characters: int = DEFAULT_MAX_INPUT_CHARACTERS,
    ) -> None:
        """Mengikat resolver, ledger, transport, api_key, live_approved, budget, max_input_characters untuk operasi GeminiRouteRouter."""
        self._resolver = resolver
        self._ledger = ledger
        self._transport = transport
        self._api_key = api_key
        self._live_approved = live_approved
        self._budget_cap = budget.cap
        self._max_input_characters = max_input_characters
        self._job_snapshots: dict[UUID, tuple[ModelRouteSnapshot, ...]] = {}
        self._jobs: dict[UUID, Job] = {}
        self._budgets: dict[UUID, ProviderRequestBudget] = {}

    @property
    def budget(self) -> ProviderRequestBudget:
        """Expose the shared cap consumed by every actual Gemini attempt."""

        job_id = _CURRENT_JOB_ID.get()
        if job_id is None or job_id not in self._budgets:
            raise RuntimeError("a logical job route snapshot must be prepared before budget access")
        return self._budgets[job_id]

    async def prepare_job(self, job: Job) -> None:
        """Freeze all 12 versions before the first call of this logical job."""

        self._job_snapshots[job.id] = await self._resolver.snapshot_for(job.tenant_id, job.user_id)
        self._jobs[job.id] = job
        self._budgets[job.id] = ProviderRequestBudget(self._budget_cap)
        _CURRENT_JOB_ID.set(job.id)

    def release_job(self, job: Job) -> None:
        """Discard only in-memory snapshot state after the queue attempt ends."""

        self._job_snapshots.pop(job.id, None)
        self._jobs.pop(job.id, None)
        self._budgets.pop(job.id, None)
        if _CURRENT_JOB_ID.get() == job.id:
            _CURRENT_JOB_ID.set(None)

    async def invoke(
        self,
        *,
        stage: PipelineStage,
        request_payload: Mapping[str, object],
        validator: Any,
    ) -> StageInvocationResult:
        """Memanggil tahap pipeline melalui rute model dengan validasi keluaran."""
        route_key = (
            REPORT_STAGE_ROUTE_KEYS.get(stage)
            or FORMAT_STAGE_ROUTE_KEYS.get(stage)
            or DAILY_STAGE_ROUTE_KEYS.get(stage)
            or INACTIVITY_STAGE_ROUTE_KEYS.get(stage)
        )
        if route_key is None:
            raise RuntimeError("report pipeline stage has no allowlisted model route")
        return await self.invoke_route(
            route_key=route_key,
            request_payload=request_payload,
            validator=validator,
            stage=stage,
        )

    async def invoke_route(
        self,
        *,
        route_key: str,
        request_payload: Mapping[str, object],
        validator: Any,
        stage: PipelineStage,
    ) -> StageInvocationResult:
        """Run one route from its immutable job snapshot; unknown keys fail closed."""

        if route_key not in MODEL_ROUTE_KEYS:
            raise RuntimeError("unknown model route key")
        job_id = _CURRENT_JOB_ID.get()
        if job_id is None:
            raise RuntimeError("a logical job route snapshot must be prepared before Gemini invocation")
        snapshots = self._job_snapshots.get(job_id)
        if snapshots is None:
            raise RuntimeError("logical job route snapshot is unavailable")
        snapshot = next((item for item in snapshots if item.route_key == route_key), None)
        if snapshot is None:
            raise RuntimeError("configured model route is missing from the job snapshot")
        budget = self._budgets.get(job_id)
        if budget is None:
            raise RuntimeError("logical job budget is unavailable")
        delegate = GeminiStageFallbackClient(
            transport=self._transport,
            api_key=self._api_key,
            live_approved=self._live_approved,
            budget=budget,
            models=snapshot.model_order,
            max_input_characters=self._max_input_characters,
        )
        job = self._jobs.get(job_id)
        if job is None:
            raise RuntimeError("logical job binding is unavailable")
        try:
            result = await delegate.invoke(stage=stage, request_payload=request_payload, validator=validator)
        except (Exception, GeminiStageCancelledError) as error:
            if isinstance(error, GeminiStageCancelledError):
                try:
                    async with asyncio.timeout(CANCELLATION_LEDGER_TIMEOUT_SECONDS):
                        await self._ledger.record_attempts(job=job, snapshot=snapshot, attempts=error.attempts)
                except Exception:
                    logging.getLogger(__name__).warning("Cancelled provider attempt ledger could not be recorded")
            else:
                await self._ledger.record_attempts(
                    job=job, snapshot=snapshot, attempts=tuple(getattr(error, "attempts", ()))
                )
            raise
        await self._ledger.record_attempts(job=job, snapshot=snapshot, attempts=result.attempts)
        return result


def gemini_provider_mode_selected() -> bool:
    """Menilai mode provider Gemini eksplisit dari environment worker."""

    return os.getenv("PROVIDER_MODE", "").strip().casefold() == "gemini"


def gemini_live_approved() -> bool:
    """Menilai gerbang live Gemini lengkap dari environment worker."""

    return (
        os.getenv("PROVIDER_MODE", "").strip().casefold() in {"live", "gemini"}
        and os.getenv("LIVE_PROVIDER_SMOKE_ENABLED", "false").strip().casefold() == "true"
        and os.getenv("TERMINAL_LIVE_GEMINI_APPROVED", "").strip().casefold() == "yes"
    )


def _validated_models(value: object) -> tuple[str, str, str, str]:
    """Memvalidasi urutan model terhadap allowlist route Gemini yang didukung."""
    decoded = json.loads(value) if isinstance(value, str) else value
    if not isinstance(decoded, list) or len(decoded) != 4 or set(decoded) != set(GEMINI_MODEL_IDS):
        raise RuntimeError("persisted model route violates the F134 allowlist")
    return tuple(str(model) for model in decoded)  # type: ignore[return-value]


def build_gemini_route_router(
    pool: Any,
    *,
    live_approved: bool,
    transport_factory: Callable[[], GeminiStageTransport] | None = None,
    max_input_characters: int | None = None,
) -> GeminiRouteRouter:
    """Membangun router Gemini kanonik dari pool dan konfigurasi environment."""

    kwargs: dict[str, Any] = {}
    if max_input_characters is not None:
        kwargs["max_input_characters"] = max_input_characters
    return GeminiRouteRouter(
        resolver=AsyncpgModelRouteResolver(pool),
        ledger=AsyncpgLlmRouteLedger(pool),
        transport=(transport_factory or configured_gemini_stage_transport)(),
        api_key=os.getenv("GEMINI_API_KEY", ""),
        live_approved=live_approved,
        budget=ProviderRequestBudget(
            read_positive_int("LLM_MAX_CALLS_PER_RUN", DEFAULT_PROVIDER_REQUEST_CAP)
        ),
        **kwargs,
    )


__all__ = [
    "AsyncpgLlmRouteLedger",
    "DAILY_STAGE_ROUTE_KEYS",
    "AsyncpgModelRouteResolver",
    "GeminiRouteRouter",
    "ModelRouteSnapshot",
    "REPORT_STAGE_ROUTE_KEYS",
    "build_gemini_route_router",
    "gemini_live_approved",
    "gemini_provider_mode_selected",
]
