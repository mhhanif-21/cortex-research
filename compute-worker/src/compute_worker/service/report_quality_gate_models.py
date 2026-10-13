"""Model data dan port untuk quality gate report."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Mapping, Optional, Protocol

from contracts.report_schemas import (
    CompressedSignalOutput,
    EvidenceReference,
    QualityFinding,
    ReportDraftOutput,
    ReportQualityOutput,
)


class QualityGateOutcome(str, enum.Enum):
    """Outcome exposed to the report orchestrator before persistence."""

    PASSED = "passed"
    PASSED_PARTIAL = "passed_partial"
    FAILED_TERMINAL = "failed_terminal"


class QualityGateInvariantError(RuntimeError):
    """Invariant internal quality gate dilanggar sehingga evaluasi tidak dapat lanjut."""


class FindingSeverity(str, enum.Enum):
    """Tingkat keparahan temuan pada gerbang kualitas laporan v2."""
    ERROR = "error"
    WARNING = "warning"


class FindingCategory(str, enum.Enum):
    """Kategori temuan pada gerbang kualitas laporan v2."""
    SCHEMA = "schema"
    SECURITY = "security"
    SCOPE = "scope"
    GROUNDING = "grounding"
    FIGURE = "figure"
    CODE_LINK = "code_link"
    COMPLETENESS = "completeness"
    SECTION_MAPPING = "section_mapping"
    LANGUAGE = "language"
    REPETITION = "repetition"
    POLICY = "policy"
    BUDGET = "budget"
    PERSISTENCE = "persistence"
    OTHER = "other"


@dataclass(frozen=True)
class QualityGateContext:
    """Trusted manifests and run facts used by deterministic checks.

    The LLM candidate cannot authorize its own evidence, figures, or links.
    Those values must be supplied by the upstream extraction and Core layers.
    """

    evidence_by_id: Mapping[str, EvidenceReference] = field(default_factory=dict)
    authorized_figure_ids: frozenset[str] = frozenset()
    explicit_code_links: frozenset[str] = frozenset()
    comparator_available: bool = True
    scope_valid: bool = True


@dataclass(frozen=True)
class SemanticChecklistResult:
    """Result returned by the model-assisted checklist boundary."""

    findings: tuple[QualityFinding, ...] = ()


class SemanticChecklistPort(Protocol):
    """Port for semantic checks; production adapter is introduced later."""

    def evaluate(
        self, candidate: ReportDraftOutput, context: QualityGateContext
    ) -> SemanticChecklistResult:
        """Evaluate semantic criteria without changing the candidate."""


@dataclass(frozen=True)
class RepairRequest:
    """Targeted repair input; whole-report replacement is not requested."""

    candidate: ReportDraftOutput
    findings: tuple[QualityFinding, ...]
    cycle: int

    @property
    def target_paths(self) -> tuple[str, ...]:
        """Return only the fields/sections identified by the failed checks."""
        return tuple(dict.fromkeys(f.target_path for f in self.findings if f.repairable))


class TargetedRepairPort(Protocol):
    """Port for a provider-backed targeted section repair."""

    def repair(self, request: RepairRequest) -> ReportDraftOutput | Mapping[str, object]:
        """Return a candidate with only the requested targets repaired."""


@dataclass(frozen=True)
class QualityGateResult:
    """Complete non-persisting result from one quality-gate evaluation."""

    outcome: QualityGateOutcome
    candidate: Optional[ReportDraftOutput]
    quality: ReportQualityOutput
    repair_cycles: int
    persist_allowed: bool
    signal: Optional[CompressedSignalOutput] = None
