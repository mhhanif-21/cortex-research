"""Konstanta, tipe hasil, dan helper murni untuk graph pipeline laporan HTML v2."""

from __future__ import annotations

import logging
from dataclasses import dataclass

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
from compute_worker.service.gemini_stage_fallback import (
    GeminiApprovalError,
    GeminiCredentialError,
    GeminiInputTooLargeError,
    GeminiProviderBudgetExceededError,
    GeminiProviderExhaustedError,
    GeminiProviderFatalError,
    GeminiRequestInvalidError,
)
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.report_materializer import CanonicalMarkdownReport
from compute_worker.service.safe_report_renderer import RenderedHtmlReport


LOGGER = logging.getLogger("compute_worker.service.html_report_pipeline")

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
