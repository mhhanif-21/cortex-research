"""Orkestrasi tahap bertipe dari perencanaan, evaluasi, sinyal hingga rendering laporan."""

from typing import Mapping

from contracts.report_pipeline_v2 import ResearchSignalOutput
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.html_report_pipeline_common import (
    HtmlReportPipelineResult, HtmlReportRun, HtmlReportStageContractError, _source_context,
)
from compute_worker.service.html_report_pipeline_planning import plan_and_write
from compute_worker.service.html_report_pipeline_quality import evaluate_and_repair
from compute_worker.service.safe_report_renderer import ReportRenderError


class HtmlReportGraphExecutionMixin:
    """Menjaga urutan tahap, artefak terakhir dan ringkasan lineage pada satu run."""

    async def execute(
        self, *, paper: NormalizedPaper, controlled_asset_urls: Mapping[str, str],
    ) -> HtmlReportPipelineResult:
        """Menjalankan plan/write, evaluate/repair, lalu signal/render secara berurutan."""
        if paper.pipeline_version != "html_single_paper_v2":
            return self._failure_result([], [], {}, "SOURCE_PIPELINE_VERSION_INVALID")
        run = HtmlReportRun(paper=paper, source_context=_source_context(paper))
        for phase in (plan_and_write, evaluate_and_repair):
            failure = await phase(self, run)
            if failure is not None:
                return run.failure(self, failure)
        return await self._signal_and_render(run, controlled_asset_urls)

    async def _signal_and_render(
        self, run: HtmlReportRun, controlled_asset_urls: Mapping[str, str],
    ) -> HtmlReportPipelineResult:
        """Menghasilkan sinyal dan HTML hanya setelah kualitas report dinyatakan layak."""
        run.signal, failure = await run.invoke(self, "5_signal", {
            "canonical_markdown": run.report.markdown_content,
            "materialized_hash": run.materialized_hash,
        }, ResearchSignalOutput)
        if failure is not None:
            run.terminal_outcome = "failed_quality"
            return run.failure(self, failure)
        try:
            rendered_html = self._renderer.render(
                report=run.report, paper=run.paper,
                controlled_asset_urls=dict(controlled_asset_urls),
            )
        except ReportRenderError:
            run.terminal_outcome = "failed_quality"
            return run.failure(self, "RENDER_VALIDATION_FAILED")
        return HtmlReportPipelineResult(
            status="SUCCEEDED", events=tuple(run.events),
            summary=self._summary(attempts=run.attempts, effective_models=run.effective_models, terminal_outcome="succeeded"),
            content_plan=run.content_plan, structure_plan=run.structure_plan,
            section_bodies=run.section_bodies, quality=run.quality,
            report=run.report, signal=run.signal, rendered_html=rendered_html,
        )
