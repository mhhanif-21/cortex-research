"""Konstanta, tipe hasil, dan helper murni untuk graph pipeline laporan HTML v2."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Mapping, TypeVar

from pydantic import BaseModel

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
)
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.report_materializer import CanonicalMarkdownReport
from compute_worker.service.safe_report_renderer import RenderedHtmlReport


LOGGER = logging.getLogger(__name__)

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


class HtmlReportStageContractError(RuntimeError):
    """Keluaran tahap tidak memenuhi tipe kontrak meskipun provider melaporkan sukses."""


OutputT = TypeVar("OutputT", bound=BaseModel)


@dataclass
class HtmlReportRun:
    """Menyimpan artefak terakhir dan telemetry satu run tanpa menyalin seluruh state."""

    paper: NormalizedPaper
    source_context: dict[str, object]
    events: list[PipelineStageEvent] = field(default_factory=list)
    attempts: list[ProviderAttemptArtifact] = field(default_factory=list)
    effective_models: dict[PipelineStage, str] = field(default_factory=dict)
    content_plan: ContentPlanOutput | None = None
    structure_plan: StructurePlanOutput | None = None
    section_bodies: SectionBodiesOutput | None = None
    quality: QualityResultOutput | None = None
    report: CanonicalMarkdownReport | None = None
    signal: ResearchSignalOutput | None = None
    content_payload: dict[str, Any] = field(default_factory=dict)
    structure_payload: dict[str, Any] = field(default_factory=dict)
    materialized_hash: str = ""
    terminal_outcome: str | None = None

    async def invoke(
        self, graph, stage: PipelineStage, untrusted_input: Mapping[str, object],
        output_type: type[OutputT],
    ) -> tuple[OutputT | None, str | None]:
        """Memanggil tahap dan memvalidasi tipe keluaran sambil memakai telemetry run bersama."""
        output, failure = await graph._invoke_stage(
            stage=stage,
            request_payload=graph._prompt_registry.build_request(stage=stage, untrusted_input=untrusted_input),
            validator=output_type.model_validate,
            events=self.events, attempts=self.attempts, effective_models=self.effective_models,
        )
        if failure is None and not isinstance(output, output_type):
            raise HtmlReportStageContractError(f"{stage} returned an unexpected output type")
        return output, failure

    def failure(self, graph, code: str) -> HtmlReportPipelineResult:
        """Membentuk kegagalan dengan artefak terakhir tanpa mengulang pemetaan per cabang."""
        return graph._failure_result(
            self.events, self.attempts, self.effective_models, code,
            content_plan=self.content_plan, structure_plan=self.structure_plan,
            section_bodies=self.section_bodies, quality=self.quality,
            report=self.report, signal=self.signal, terminal_outcome=self.terminal_outcome,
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
    """Membangun temuan quality gate dengan kode, target dan pesan yang konsisten."""
    return QualityFindingV2(
        finding_id=f"graph:{code.casefold()}",
        code=code,
        severity="error",
        category=category,  # type: ignore[arg-type]
        message=message,
    )


def _safe_finding_payload(finding: QualityFindingV2) -> dict[str, object]:
    """Mengambil metadata temuan kualitas yang aman untuk ringkasan kegagalan."""
    return {
        "finding_id": finding.finding_id,
        "code": finding.code,
        "category": finding.category,
        "message": finding.message,
        "repairable_section_ids": list(finding.repairable_section_ids),
    }


def _markdown_hash(markdown: str) -> str:
    """Menghitung hash Markdown kanonik untuk provenance hasil laporan."""
    import hashlib

    return f"sha256:{hashlib.sha256(markdown.encode('utf-8')).hexdigest()}"


def _preflight_failure_code(error: Exception) -> str:
    """Memetakan kegagalan praeksekusi menjadi kode outcome publik yang aman."""
    if isinstance(error, GeminiCredentialError):
        return "PROVIDER_CREDENTIAL_UNAVAILABLE"
    if isinstance(error, GeminiApprovalError):
        return "PROVIDER_APPROVAL_DENIED"
    if isinstance(error, GeminiInputTooLargeError):
        return "PROVIDER_INPUT_TOO_LARGE"
    return "PROVIDER_REQUEST_INVALID"


def _provider_failure_code(error: Exception) -> str:
    """Memetakan kegagalan provider ke kode outcome pipeline laporan."""
    if isinstance(error, GeminiProviderBudgetExceededError):
        return "PROVIDER_BUDGET_EXHAUSTED"
    if isinstance(error, GeminiProviderExhaustedError):
        return "PROVIDER_FALLBACK_EXHAUSTED"
    if isinstance(error, GeminiProviderFatalError):
        return f"PROVIDER_{error.failure_kind.upper()}"
    return "PROVIDER_FAILED"
