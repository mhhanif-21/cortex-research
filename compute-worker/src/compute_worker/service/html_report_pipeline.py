"""The isolated ``html_single_paper_v2`` report graph.

It intentionally does not share routing with the legacy comparator graph. The
graph is in-memory until Batch 6 adds versioned checkpoints and persistence.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Mapping, Sequence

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
from compute_worker.service.html_report_pipeline_common import (
    HtmlReportPipelineResult,
    LOGGER,
    MAX_V2_REPAIR_CYCLES,
    PIPELINE_V2_STAGES,
    PipelineStageEvent,
    _markdown_hash,
    _preflight_failure_code,
    _provider_failure_code,
    _quality_finding,
    _safe_finding_payload,
    _source_context,
)
from compute_worker.service.html_report_pipeline_execution import (
    HtmlReportGraphExecutionMixin,
)
from compute_worker.service.html_report_pipeline_stages import HtmlReportGraphStageMixin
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


class HtmlSinglePaperReportGraph(HtmlReportGraphExecutionMixin, HtmlReportGraphStageMixin):
    """Run exactly the approved v2 stages with bounded repair and no legacy nodes."""


__all__ = [
    "HtmlReportPipelineResult",
    "HtmlSinglePaperReportGraph",
    "MAX_V2_REPAIR_CYCLES",
    "PIPELINE_V2_STAGES",
    "PipelineStageEvent",
]
