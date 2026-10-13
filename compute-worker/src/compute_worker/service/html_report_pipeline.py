"""Graf laporan html_single_paper_v2 yang terisolasi."""

from __future__ import annotations


from compute_worker.service.html_report_pipeline_common import (
    HtmlReportPipelineResult,
    MAX_V2_REPAIR_CYCLES,
    PIPELINE_V2_STAGES,
    PipelineStageEvent,
)
from compute_worker.service.html_report_pipeline_execution import (
    HtmlReportGraphExecutionMixin,
)
from compute_worker.service.html_report_pipeline_stages import HtmlReportGraphStageMixin


class HtmlSinglePaperReportGraph(HtmlReportGraphExecutionMixin, HtmlReportGraphStageMixin):
    """Run exactly the approved v2 stages with bounded repair and no legacy nodes."""


__all__ = [
    "HtmlReportPipelineResult",
    "HtmlSinglePaperReportGraph",
    "MAX_V2_REPAIR_CYCLES",
    "PIPELINE_V2_STAGES",
    "PipelineStageEvent",
]
