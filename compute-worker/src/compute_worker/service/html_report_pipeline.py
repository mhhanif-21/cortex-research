"""The isolated ``html_single_paper_v2`` report graph.

It intentionally does not share routing with the legacy comparator graph. The
graph is in-memory until Batch 6 adds versioned checkpoints and persistence.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Mapping, Sequence

LOGGER = logging.getLogger(__name__)

from contracts.report_pipeline_v2 import (
    ContentPlanOutput,
    PipelineRunSummary,
    PipelineStage,
    ProviderAttemptArtifact,
    QualityFindingV2,
    QualityResultOutput,
    ResearchSignalOutput,
    SectionBodiesOutput,
    StructurePlanOutput,
)
from compute_worker.domain.html_pipeline_prompt_registry import HtmlPipelinePromptRegistry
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
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.report_materializer import (
    CanonicalMarkdownReport,
    HtmlReportMaterializer,
    ReportMaterializationError,
)
from compute_worker.service.report_quality_v2 import (
    V2DeterministicQualityGate,
    V2QualityGateResult,
)
from compute_worker.service.safe_report_renderer import (
    RenderedHtmlReport,
    ReportRenderError,
    SafeReportHtmlRenderer,
)


PIPELINE_V2_STAGES: tuple[PipelineStage, ...] = (
    "1a_content_plan",
    "1b_structure_plan",
    "3_write",
    "4_evaluate",
    "4b_repair",
    "5_signal",
)
MAX_V2_REPAIR_CYCLES = 3


@dataclass(frozen=True)
class PipelineStageEvent:
    """Safe state transition record without prompt/source/provider raw content."""

    stage: PipelineStage
    status: str
    effective_model: str | None
    attempt_count: int
    failure_code: str | None = None


@dataclass(frozen=True)
class HtmlReportPipelineResult:
    """Non-persisted final result for the new single-paper workflow."""

    status: str
    events: tuple[PipelineStageEvent, ...]
    summary: PipelineRunSummary
    content_plan: ContentPlanOutput | None = None
    structure_plan: StructurePlanOutput | None = None
    section_bodies: SectionBodiesOutput | None = None
    quality: QualityResultOutput | None = None
    report: CanonicalMarkdownReport | None = None
    signal: ResearchSignalOutput | None = None
    rendered_html: RenderedHtmlReport | None = None
    failure_code: str | None = None


class HtmlSinglePaperReportGraph:
    """Run exactly the approved v2 stages with bounded repair and no legacy nodes."""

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
        if max_repair_cycles < 0:
            raise ValueError("max_repair_cycles must not be negative")
        self._provider = provider
        self._materializer = materializer or HtmlReportMaterializer()
        self._quality_gate = quality_gate or V2DeterministicQualityGate()
        self._renderer = renderer or SafeReportHtmlRenderer()
        self._prompt_registry = prompt_registry or HtmlPipelinePromptRegistry()
        self._max_repair_cycles = max_repair_cycles

    async def execute(
        self,
        *,
        paper: NormalizedPaper,
        controlled_asset_urls: Mapping[str, str],
    ) -> HtmlReportPipelineResult:
        """Execute source plan → structure → bodies → evaluate/repair → signal → render."""

        if paper.pipeline_version != "html_single_paper_v2":
            return self._failure_result([], [], {}, "SOURCE_PIPELINE_VERSION_INVALID")

        events: list[PipelineStageEvent] = []
        attempts: list[ProviderAttemptArtifact] = []
        effective_models: dict[PipelineStage, str] = {}
        source_context = _source_context(paper)

        content_plan, failure = await self._invoke_stage(
            stage="1a_content_plan",
            request_payload=self._prompt_registry.build_request(
                stage="1a_content_plan",
                untrusted_input={"normalized_source": source_context},
            ),
            validator=ContentPlanOutput.model_validate,
            events=events,
            attempts=attempts,
            effective_models=effective_models,
        )
        if failure is not None:
            return self._failure_result(events, attempts, effective_models, failure)
        assert isinstance(content_plan, ContentPlanOutput)

        structure_plan, failure = await self._invoke_stage(
            stage="1b_structure_plan",
            request_payload=self._prompt_registry.build_request(
                stage="1b_structure_plan",
                untrusted_input={
                    "normalized_source": source_context,
                    "content_plan": content_plan.model_dump(mode="json"),
                },
            ),
            validator=StructurePlanOutput.model_validate,
            events=events,
            attempts=attempts,
            effective_models=effective_models,
        )
        if failure is not None:
            return self._failure_result(
                events, attempts, effective_models, failure, content_plan=content_plan
            )
        assert isinstance(structure_plan, StructurePlanOutput)

        section_bodies, failure = await self._invoke_stage(
            stage="3_write",
            request_payload=self._prompt_registry.build_request(
                stage="3_write",
                untrusted_input={
                    "normalized_source": source_context,
                    "content_plan": content_plan.model_dump(mode="json"),
                    "structure_plan": structure_plan.model_dump(mode="json"),
                },
            ),
            validator=SectionBodiesOutput.model_validate,
            events=events,
            attempts=attempts,
            effective_models=effective_models,
        )
        if failure is not None:
            return self._failure_result(
                events,
                attempts,
                effective_models,
                failure,
                content_plan=content_plan,
                structure_plan=structure_plan,
            )
        assert isinstance(section_bodies, SectionBodiesOutput)

        repair_cycles = 0
        while True:
            try:
                report = self._materializer.materialize(
                    paper=paper,
                    content_plan=content_plan,
                    structure_plan=structure_plan,
                    section_bodies=section_bodies,
                )
            except ReportMaterializationError as exc:
                LOGGER.error("Report materialization invariant failed: %s", exc)
                return self._failure_result(
                    events,
                    attempts,
                    effective_models,
                    "MATERIALIZATION_INVARIANT_FAILED",
                    content_plan=content_plan,
                    structure_plan=structure_plan,
                    section_bodies=section_bodies,
                    terminal_outcome="failed_quality",
                )

            evaluator_output, failure = await self._invoke_stage(
                stage="4_evaluate",
                request_payload=self._prompt_registry.build_request(
                    stage="4_evaluate",
                    untrusted_input={
                        "canonical_markdown": report.markdown_content,
                        "materialized_hash": _markdown_hash(report.markdown_content),
                        "source_section_ids": list(report.source_section_ids),
                        "visual_ids": list(report.visual_ids),
                    },
                ),
                validator=QualityResultOutput.model_validate,
                events=events,
                attempts=attempts,
                effective_models=effective_models,
            )
            if failure is not None:
                return self._failure_result(
                    events,
                    attempts,
                    effective_models,
                    failure,
                    content_plan=content_plan,
                    structure_plan=structure_plan,
                    section_bodies=section_bodies,
                    report=report,
                )
            assert isinstance(evaluator_output, QualityResultOutput)
            evaluator_findings = list(evaluator_output.evaluator_findings)
            if evaluator_output.materialized_hash != _markdown_hash(report.markdown_content):
                evaluator_findings.append(_quality_finding(
                    code="EVALUATOR_INPUT_HASH_MISMATCH",
                    category="schema",
                    message="Evaluator result does not bind to the current materialized report.",
                ))
            quality_result = self._quality_gate.evaluate(
                paper=paper,
                content_plan=content_plan,
                structure_plan=structure_plan,
                section_bodies=section_bodies,
                report=report,
                evaluator_findings=evaluator_findings,
            )
            if quality_result.persist_allowed:
                break
            if repair_cycles >= self._max_repair_cycles or not quality_result.repairable_section_ids:
                return self._failure_result(
                    events,
                    attempts,
                    effective_models,
                    "QUALITY_GATE_FAILED",
                    content_plan=content_plan,
                    structure_plan=structure_plan,
                    section_bodies=section_bodies,
                    quality=quality_result.quality,
                    report=report,
                    terminal_outcome="failed_quality",
                )

            repair_cycles += 1
            repaired_bodies, failure = await self._invoke_stage(
                stage="4b_repair",
                request_payload=self._prompt_registry.build_request(
                    stage="4b_repair",
                    untrusted_input={
                        "repair_cycle": repair_cycles,
                        "repairable_section_ids": list(quality_result.repairable_section_ids),
                        "safe_findings": [_safe_finding_payload(item) for item in quality_result.quality.evaluator_findings],
                        "section_bodies": section_bodies.model_dump(mode="json"),
                        "structure_plan": structure_plan.model_dump(mode="json"),
                    },
                ),
                validator=SectionBodiesOutput.model_validate,
                events=events,
                attempts=attempts,
                effective_models=effective_models,
            )
            if failure is not None:
                return self._failure_result(
                    events,
                    attempts,
                    effective_models,
                    failure,
                    content_plan=content_plan,
                    structure_plan=structure_plan,
                    section_bodies=section_bodies,
                    quality=quality_result.quality,
                    report=report,
                )
            assert isinstance(repaired_bodies, SectionBodiesOutput)
            section_bodies = repaired_bodies

        signal, failure = await self._invoke_stage(
            stage="5_signal",
            request_payload=self._prompt_registry.build_request(
                stage="5_signal",
                untrusted_input={
                    "canonical_markdown": report.markdown_content,
                    "materialized_hash": _markdown_hash(report.markdown_content),
                },
            ),
            validator=ResearchSignalOutput.model_validate,
            events=events,
            attempts=attempts,
            effective_models=effective_models,
        )
        if failure is not None:
            return self._failure_result(
                events,
                attempts,
                effective_models,
                failure,
                content_plan=content_plan,
                structure_plan=structure_plan,
                section_bodies=section_bodies,
                quality=quality_result.quality,
                report=report,
                terminal_outcome="failed_quality",
            )
        assert isinstance(signal, ResearchSignalOutput)

        try:
            rendered_html = self._renderer.render(
                report=report,
                paper=paper,
                controlled_asset_urls=dict(controlled_asset_urls),
            )
        except ReportRenderError:
            return self._failure_result(
                events,
                attempts,
                effective_models,
                "RENDER_VALIDATION_FAILED",
                content_plan=content_plan,
                structure_plan=structure_plan,
                section_bodies=section_bodies,
                quality=quality_result.quality,
                report=report,
                signal=signal,
                terminal_outcome="failed_quality",
            )

        summary = self._summary(
            attempts=attempts,
            effective_models=effective_models,
            terminal_outcome="succeeded",
        )
        return HtmlReportPipelineResult(
            status="SUCCEEDED",
            events=tuple(events),
            summary=summary,
            content_plan=content_plan,
            structure_plan=structure_plan,
            section_bodies=section_bodies,
            quality=quality_result.quality,
            report=report,
            signal=signal,
            rendered_html=rendered_html,
        )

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


def _source_context(paper: NormalizedPaper) -> dict[str, object]:
    """Build a data-only normalized source view for future prompt binding."""

    return {
        "paper": {
            "paper_identifier": paper.paper_identifier,
            "title": paper.title,
            "source_hash": paper.source_hash,
            "source_mode": paper.source_mode,
        },
        "reportable_outline": [
            {
                "source_section_id": section.section_id,
                "heading": section.heading,
                "heading_level": section.heading_level,
                "section_kind": section.kind,
                "direct_text": section.direct_text,
            }
            for section in paper.reportable_outline
        ],
        "visual_manifest": [
            {
                "visual_id": visual.visual_id,
                "kind": visual.kind,
                "source_section_id": visual.source_section_id,
                "caption_source": visual.caption,
                "table_rows": [list(row) for row in visual.table_rows],
                "page_number": visual.page_number,
                "source_hash": visual.source_hash,
                "asset_hash": visual.asset_hash,
                "mime_type": visual.mime_type,
            }
            for visual in paper.visual_manifest
        ],
    }


def _quality_finding(*, code: str, category: str, message: str) -> QualityFindingV2:
    return QualityFindingV2(
        finding_id=f"graph:{code.casefold()}",
        code=code,
        severity="error",
        category=category,  # type: ignore[arg-type]
        message=message,
    )


def _safe_finding_payload(finding: QualityFindingV2) -> dict[str, object]:
    return {
        "finding_id": finding.finding_id,
        "code": finding.code,
        "category": finding.category,
        "message": finding.message,
        "repairable_section_ids": list(finding.repairable_section_ids),
    }


def _markdown_hash(markdown: str) -> str:
    import hashlib

    return f"sha256:{hashlib.sha256(markdown.encode('utf-8')).hexdigest()}"


def _preflight_failure_code(error: Exception) -> str:
    if isinstance(error, GeminiCredentialError):
        return "PROVIDER_CREDENTIAL_UNAVAILABLE"
    if isinstance(error, GeminiApprovalError):
        return "PROVIDER_APPROVAL_DENIED"
    if isinstance(error, GeminiInputTooLargeError):
        return "PROVIDER_INPUT_TOO_LARGE"
    return "PROVIDER_REQUEST_INVALID"


def _provider_failure_code(error: Exception) -> str:
    if isinstance(error, GeminiProviderBudgetExceededError):
        return "PROVIDER_BUDGET_EXHAUSTED"
    if isinstance(error, GeminiProviderExhaustedError):
        return "PROVIDER_FALLBACK_EXHAUSTED"
    if isinstance(error, GeminiProviderFatalError):
        return f"PROVIDER_{error.failure_kind.upper()}"
    return "PROVIDER_FAILED"


__all__ = [
    "HtmlReportPipelineResult",
    "HtmlSinglePaperReportGraph",
    "MAX_V2_REPAIR_CYCLES",
    "PIPELINE_V2_STAGES",
    "PipelineStageEvent",
]
