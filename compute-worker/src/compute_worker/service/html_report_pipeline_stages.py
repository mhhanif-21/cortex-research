"""Mixin konstruksi dan pemanggilan tahap graph pipeline laporan HTML v2."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from contracts.report_pipeline_v2 import (
    ContentPlanOutput,
    PipelineRunSummary,
    PipelineStage,
    ProviderAttemptArtifact,
    QualityResultOutput,
    ResearchSignalOutput,
    SectionBodiesOutput,
    StructurePlanOutput,
)
from compute_worker.service.gemini_stage_fallback import (
    GeminiApprovalError,
    GeminiCredentialError,
    GeminiInputTooLargeError,
    GeminiProviderBudgetExceededError,
    GeminiProviderExhaustedError,
    GeminiProviderFatalError,
    GeminiRequestInvalidError,
    GeminiStageFallbackClient,
    StageInvocationResult,
)
from compute_worker.domain.html_pipeline_prompt_registry import HtmlPipelinePromptRegistry
from compute_worker.service.html_report_pipeline_common import (
    HtmlReportPipelineResult,
    MAX_V2_REPAIR_CYCLES,
    PIPELINE_V2_STAGES,
    PipelineStageEvent,
    _preflight_failure_code,
    _provider_failure_code,
)
from compute_worker.service.report_materializer import (
    CanonicalMarkdownReport,
    HtmlReportMaterializer,
)
from compute_worker.service.report_quality_v2 import V2DeterministicQualityGate
from compute_worker.service.safe_report_renderer import SafeReportHtmlRenderer


class HtmlReportGraphStageMixin:
    """Menyediakan konstruktor graph dan utilitas pemanggilan tiap tahap v2."""

    def __init__(
        self,
        *,
        provider: GeminiStageFallbackClient,
        materializer: HtmlReportMaterializer | None = None,
        quality_gate: V2DeterministicQualityGate | None = None,
        renderer: SafeReportHtmlRenderer | None = None,
        prompt_registry: HtmlPipelinePromptRegistry | None = None,
        max_repair_cycles: int = MAX_V2_REPAIR_CYCLES,
    ) -> None:
        """Mengikat provider, materializer, quality_gate, renderer, prompt_registry, max_repair_cycles untuk operasi HtmlReportGraphStageMixin."""
        if max_repair_cycles < 0:
            raise ValueError("max_repair_cycles must not be negative")
        self._provider = provider
        self._materializer = materializer or HtmlReportMaterializer()
        self._quality_gate = quality_gate or V2DeterministicQualityGate()
        self._renderer = renderer or SafeReportHtmlRenderer()
        self._prompt_registry = prompt_registry or HtmlPipelinePromptRegistry()
        self._max_repair_cycles = max_repair_cycles

    async def _invoke_stage(
        self,
        *,
        stage: PipelineStage,
        request_payload: Mapping[str, object],
        validator: Any,
        events: list[PipelineStageEvent],
        attempts: list[ProviderAttemptArtifact],
        effective_models: dict[PipelineStage, str],
    ) -> tuple[object | None, str | None]:
        """Menjalankan tahap provider dengan kontrak input, budget dan batas kegagalan graph."""
        try:
            result: StageInvocationResult[Any] = await self._provider.invoke(
                stage=stage,
                request_payload=request_payload,
                validator=validator,
            )
        except (GeminiCredentialError, GeminiApprovalError, GeminiInputTooLargeError, GeminiRequestInvalidError) as error:
            return None, _preflight_failure_code(error)
        except (GeminiProviderBudgetExceededError, GeminiProviderExhaustedError, GeminiProviderFatalError) as error:
            stage_attempts = tuple(error.attempts)
            attempts.extend(stage_attempts)
            if stage_attempts:
                effective_models[stage] = stage_attempts[-1].model
            events.append(PipelineStageEvent(
                stage=stage,
                status="failed",
                effective_model=effective_models.get(stage),
                attempt_count=len(stage_attempts),
                failure_code=_provider_failure_code(error),
            ))
            return None, _provider_failure_code(error)

        attempts.extend(result.attempts)
        effective_models[stage] = result.effective_model
        events.append(PipelineStageEvent(
            stage=stage,
            status="succeeded",
            effective_model=result.effective_model,
            attempt_count=len(result.attempts),
        ))
        return result.payload, None

    def _failure_result(
        self,
        events: Sequence[PipelineStageEvent],
        attempts: Sequence[ProviderAttemptArtifact],
        effective_models: Mapping[PipelineStage, str],
        failure_code: str,
        *,
        content_plan: ContentPlanOutput | None = None,
        structure_plan: StructurePlanOutput | None = None,
        section_bodies: SectionBodiesOutput | None = None,
        quality: QualityResultOutput | None = None,
        report: CanonicalMarkdownReport | None = None,
        signal: ResearchSignalOutput | None = None,
        terminal_outcome: str | None = None,
    ) -> HtmlReportPipelineResult:
        """Membangun hasil pipeline gagal dari state dan provenance tahap terakhir."""
        resolved_outcome = terminal_outcome or (
            "failed_budget" if failure_code in {"PROVIDER_BUDGET_EXHAUSTED", "PROVIDER_FALLBACK_EXHAUSTED"}
            else "failed_provider"
        )
        return HtmlReportPipelineResult(
            status="FAILED",
            events=tuple(events),
            summary=self._summary(
                attempts=attempts,
                effective_models=effective_models,
                terminal_outcome=resolved_outcome,
                failure_code=failure_code,
            ),
            content_plan=content_plan,
            structure_plan=structure_plan,
            section_bodies=section_bodies,
            quality=quality,
            report=report,
            signal=signal,
            failure_code=failure_code,
        )

    def _summary(
        self,
        *,
        attempts: Sequence[ProviderAttemptArtifact],
        effective_models: Mapping[PipelineStage, str],
        terminal_outcome: str,
        failure_code: str | None = None,
    ) -> PipelineRunSummary:
        """Meringkas pemakaian provider dan outcome tahap tanpa memuat konten mentah."""
        executed_stages = list(effective_models)
        skipped_stages = {
            stage: failure_code or "not_reached"
            for stage in PIPELINE_V2_STAGES
            if stage not in effective_models
        }
        return PipelineRunSummary(
            terminal_outcome=terminal_outcome,  # type: ignore[arg-type]
            executed_stages=executed_stages,
            skipped_stages=skipped_stages,
            effective_models=dict(effective_models),
            provider_requests_used=len(attempts),
            provider_request_cap=self._provider.budget.cap,
            attempts=list(attempts),
        )
