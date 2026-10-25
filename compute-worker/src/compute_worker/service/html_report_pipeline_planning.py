"""Tahap perencanaan dan penulisan awal dengan serialisasi plan sekali per run."""

from contracts.report_pipeline_v2 import ContentPlanOutput, SectionBodiesOutput, StructurePlanOutput
from compute_worker.service.html_report_pipeline_common import HtmlReportRun


async def plan_and_write(graph, run: HtmlReportRun) -> str | None:
    """Menyusun content plan, structure plan, dan body sambil mempertahankan artefak terakhir."""
    run.content_plan, failure = await run.invoke(
        graph, "1a_content_plan", {"normalized_source": run.source_context}, ContentPlanOutput,
    )
    if failure is not None:
        return failure
    run.content_payload = run.content_plan.model_dump(mode="json")
    run.structure_plan, failure = await run.invoke(
        graph, "1b_structure_plan", {
            "normalized_source": run.source_context, "content_plan": run.content_payload,
        }, StructurePlanOutput,
    )
    if failure is not None:
        return failure
    run.structure_payload = run.structure_plan.model_dump(mode="json")
    run.section_bodies, failure = await run.invoke(
        graph, "3_write", {
            "normalized_source": run.source_context,
            "content_plan": run.content_payload, "structure_plan": run.structure_payload,
        }, SectionBodiesOutput,
    )
    return failure
