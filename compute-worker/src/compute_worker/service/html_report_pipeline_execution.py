"""Mixin orkestrasi eksekusi tahapan penuh graph laporan HTML v2."""

from __future__ import annotations

from typing import Mapping

from contracts.report_pipeline_v2 import (
    ContentPlanOutput,
    PipelineStage,
    ProviderAttemptArtifact,
    QualityResultOutput,
    ResearchSignalOutput,
    SectionBodiesOutput,
    StructurePlanOutput,
)
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.html_report_pipeline_common import (
    HtmlReportPipelineResult,
    LOGGER,
    PipelineStageEvent,
    _markdown_hash,
    _quality_finding,
    _safe_finding_payload,
    _source_context,
)
from compute_worker.service.report_materializer import ReportMaterializationError
from compute_worker.service.safe_report_renderer import ReportRenderError


class HtmlReportStageContractError(RuntimeError):
    """Output tahap pipeline tidak sesuai tipe kontraknya saat tidak ada failure."""


class HtmlReportGraphExecutionMixin:
    """Menjalankan seluruh tahap v2 dengan batas perbaikan dan tanpa node legacy."""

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
        if not isinstance(content_plan, ContentPlanOutput):
            raise HtmlReportStageContractError("content_plan stage returned an unexpected output type")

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
        if not isinstance(structure_plan, StructurePlanOutput):
            raise HtmlReportStageContractError("structure_plan stage returned an unexpected output type")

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
        if not isinstance(section_bodies, SectionBodiesOutput):
            raise HtmlReportStageContractError("write stage returned an unexpected output type")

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
            if not isinstance(evaluator_output, QualityResultOutput):
                raise HtmlReportStageContractError("evaluate stage returned an unexpected output type")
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
            if not isinstance(repaired_bodies, SectionBodiesOutput):
                raise HtmlReportStageContractError("repair stage returned an unexpected output type")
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
        if not isinstance(signal, ResearchSignalOutput):
            raise HtmlReportStageContractError("signal stage returned an unexpected output type")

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
