"""Tipe hasil, event, dan konstanta untuk report state graph."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Callable, Optional

from contracts.report_schemas import (
    CompressedSignalOutput,
    ReportDraftOutput,
    ReportQualityOutput,
)
from contracts.report_workflow import (
    CandidateFilterOutput,
    ResearchPlanOutput,
    SearchKeywordOutput,
    TradeoffOutput,
)
from compute_worker.domain.llm_lineage import ValidationStatus


HARD_CALL_CAP = 30
MAX_FILTER_CALLS = 16
MAX_TRADEOFF_CALLS = 3
MAX_REPAIR_CYCLES = 3
MAX_RETRIES_PER_CALL = 1

_DELIMITER_RE = re.compile(r"</?(?:paper_content|comparator_content|paper_metadata)>", re.IGNORECASE)


@dataclass(frozen=True)
class StateEvent:
    """Safe owner-facing state metadata; never contains raw provider content."""

    state: str
    prompt_id: str
    prompt_version: str
    schema_id: str
    input_visibility: str
    output_visibility: str
    schema_valid: bool
    call_count: int
    latency_ms: Optional[int]
    next_action: str
    error_code: Optional[str] = None
    validation_status: str = ValidationStatus.NOT_RUN.value
    validation_finding_codes: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    retry_number: int = 0


@dataclass(frozen=True)
class ReportGraphResult:
    """Hasil eksekusi graf state laporan beserta peristiwa dan draf keluarannya."""
    status: str
    call_count: int
    events: tuple[StateEvent, ...]
    report: Optional[ReportDraftOutput] = None
    signal: Optional[CompressedSignalOutput] = None
    failure_code: Optional[str] = None
    failure_reason: Optional[str] = None


@dataclass
class _GraphState:
    """State antara graph laporan yang menyimpan artefak tahap dan metadata eksekusinya."""
    plan: Optional[ResearchPlanOutput] = None
    keywords: Optional[SearchKeywordOutput] = None
    filters: list[CandidateFilterOutput] = field(default_factory=list)
    tradeoffs: list[TradeoffOutput] = field(default_factory=list)
    report: Optional[ReportDraftOutput] = None
    quality: Optional[ReportQualityOutput] = None
    signal: Optional[CompressedSignalOutput] = None


ValidationRecorder = Callable[..., object]
CheckpointRecorder = Callable[..., object]
