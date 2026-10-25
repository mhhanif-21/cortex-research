"""Evaluasi dan repair terbatas dengan hash tunggal per versi markdown materialisasi."""

from contracts.report_pipeline_v2 import QualityResultOutput, SectionBodiesOutput
from compute_worker.service.html_report_pipeline_common import (
    HtmlReportRun, LOGGER, _markdown_hash, _quality_finding, _safe_finding_payload,
)
from compute_worker.service.report_materializer import ReportMaterializationError


async def evaluate_and_repair(graph, run: HtmlReportRun) -> str | None:
    """Mematerialisasi ulang setelah repair dan menghentikan hasil yang tidak memenuhi gate."""
    repair_cycles = 0
    while True:
        # Artefak evaluasi lama tidak boleh dianggap hasil body repair yang baru.
        run.report = None
        run.quality = None
        try:
            run.report = graph._materializer.materialize(
                paper=run.paper, content_plan=run.content_plan,
                structure_plan=run.structure_plan, section_bodies=run.section_bodies,
            )
        except ReportMaterializationError as exc:
            LOGGER.error("Report materialization invariant failed: %s", exc)
            run.terminal_outcome = "failed_quality"
            return "MATERIALIZATION_INVARIANT_FAILED"

        run.materialized_hash = _markdown_hash(run.report.markdown_content)
        evaluator, failure = await run.invoke(graph, "4_evaluate", {
            "canonical_markdown": run.report.markdown_content,
            "materialized_hash": run.materialized_hash,
            "source_section_ids": list(run.report.source_section_ids),
            "visual_ids": list(run.report.visual_ids),
        }, QualityResultOutput)
        if failure is not None:
            return failure
        findings = list(evaluator.evaluator_findings)
        if evaluator.materialized_hash != run.materialized_hash:
            findings.append(_quality_finding(
                code="EVALUATOR_INPUT_HASH_MISMATCH", category="schema",
                message="Evaluator result does not bind to the current materialized report.",
            ))
        decision = graph._quality_gate.evaluate(
            paper=run.paper, content_plan=run.content_plan,
            structure_plan=run.structure_plan, section_bodies=run.section_bodies,
            report=run.report, evaluator_findings=findings,
        )
        run.quality = decision.quality
        if decision.persist_allowed:
            return None
        if repair_cycles >= graph._max_repair_cycles or not decision.repairable_section_ids:
            run.terminal_outcome = "failed_quality"
            return "QUALITY_GATE_FAILED"

        repair_cycles += 1
        repaired, failure = await run.invoke(graph, "4b_repair", {
            "repair_cycle": repair_cycles,
            "repairable_section_ids": list(decision.repairable_section_ids),
            "safe_findings": [_safe_finding_payload(item) for item in decision.quality.evaluator_findings],
            "section_bodies": run.section_bodies.model_dump(mode="json"),
            "structure_plan": run.structure_payload,
        }, SectionBodiesOutput)
        if failure is not None:
            return failure
        run.section_bodies = repaired
