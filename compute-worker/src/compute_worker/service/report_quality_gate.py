"""Quality gate and bounded repair coordinator for report candidates.

The gate is intentionally independent from provider clients and persistence. It
accepts a candidate, validates it in the order defined by AID-007, and returns
an explicit outcome that the future orchestration layer can persist atomically.
Untrusted paper text is inspected as data; it is never interpreted as policy.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Mapping, Optional, Protocol, Sequence

from pydantic import ValidationError

from contracts.report_schemas import (
    CompressedSignalOutput,
    EvidenceReference,
    QualityFinding,
    ReportDraftOutput,
    ReportQualityOutput,
)
from compute_worker.domain.report_run import MAX_REPAIR_CYCLES


class QualityGateOutcome(str, enum.Enum):
    """Outcome exposed to the report orchestrator before persistence."""

    PASSED = "passed"
    PASSED_PARTIAL = "passed_partial"
    FAILED_TERMINAL = "failed_terminal"


class FindingSeverity(str, enum.Enum):
    ERROR = "error"
    WARNING = "warning"


class FindingCategory(str, enum.Enum):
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


_UNSAFE_MARKDOWN_PATTERNS = (
    (re.compile(r"<\s*(script|style|iframe|object|embed)\b", re.IGNORECASE), "unsafe HTML tag"),
    (re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE), "HTML event handler"),
    (re.compile(r"\b(?:javascript|vbscript|data):", re.IGNORECASE), "active URI scheme"),
)
_MARKDOWN_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+[^)]*)?\)")
_FIGURE_ID_RE = re.compile(r"\bfigure-[A-Za-z0-9._-]+\b")
_CODE_HOST_MARKERS = ("github.com/", "gitlab.com/", "bitbucket.org/", "codeberg.org/")
_MARKDOWN_HEADING_RE = re.compile(
    r"(?im)^\s{0,3}#{1,6}\s+(?P<title>[^\n]+?)\s*#*\s*$"
)
_NO_COMPARATOR_RE = re.compile(
    r"(?i)\b(?:tidak\s+(?:ada|tersedia|ditemukan)|belum\s+tersedia)\s+"
    r"(?:paper\s+)?(?:pembanding|komparator)|\bno\s+(?:comparator|comparison)\b"
)
_MANDATORY_SECTION_ALIASES = {
    "executive_summary": ("ringkasan eksekutif", "executive summary"),
    "context_and_motivation": (
        "konteks dan motivasi",
        "context and motivation",
        "background and motivation",
    ),
    "contribution_content": (
        "isi kontribusi",
        "kontribusi utama",
        "main contribution",
        "contribution content",
    ),
    "related_work_comparison": (
        "perbandingan paper sejenis",
        "perbandingan dengan paper sejenis",
        "perbandingan paper",
        "related work comparison",
        "comparison with related work",
    ),
    "closing_notes": (
        "catatan penutup",
        "closing notes",
        "conclusion and limitations",
    ),
}


def _finding(
    *,
    code: str,
    category: FindingCategory,
    target_path: str,
    reason: str,
    required_action: str,
    severity: FindingSeverity = FindingSeverity.ERROR,
    repairable: bool = False,
    hard_block: bool = False,
) -> QualityFinding:
    """Build one stable, serializable finding for logs and audit output."""
    return QualityFinding(
        finding_id=f"{code.lower()}:{target_path}",
        code=code,
        severity=severity.value,
        category=category.value,
        target_path=target_path,
        reason=reason,
        required_action=required_action,
        repairable=repairable,
        hard_block=hard_block,
    )


def _normalize_heading(title: str) -> str:
    """Normalize numbered/markdown headings without interpreting body text."""

    title = re.sub(r"^[\s\d.)-]+", "", title)
    return re.sub(r"[^a-z0-9]+", " ", title.casefold()).strip()


def mandatory_section_findings(
    markdown_content: str, *, comparator_available: bool
) -> list[QualityFinding]:
    """Return deterministic AID-005 findings for the report information architecture."""

    headings = list(_MARKDOWN_HEADING_RE.finditer(markdown_content))
    sections: dict[str, str] = {}
    for index, match in enumerate(headings):
        normalized_title = _normalize_heading(match.group("title"))
        section_id = next(
            (
                candidate_id
                for candidate_id, aliases in _MANDATORY_SECTION_ALIASES.items()
                if normalized_title in aliases
            ),
            None,
        )
        if section_id is None:
            continue
        body_start = match.end()
        body_end = (
            headings[index + 1].start()
            if index + 1 < len(headings)
            else len(markdown_content)
        )
        sections.setdefault(section_id, markdown_content[body_start:body_end].strip())

    findings: list[QualityFinding] = []
    for section_id in (
        "executive_summary",
        "context_and_motivation",
        "contribution_content",
        "closing_notes",
    ):
        body = sections.get(section_id)
        if body is None:
            findings.append(
                _finding(
                    code="REPORT_SECTION_MISSING",
                    category=FindingCategory.SECTION_MAPPING,
                    target_path=f"markdown_content.{section_id}",
                    reason=f"Section wajib {section_id} tidak ditemukan.",
                    required_action="Tambahkan heading canonical/equivalent beserta isi yang grounded.",
                    repairable=True,
                )
            )
        elif not body:
            findings.append(
                _finding(
                    code="REPORT_SECTION_EMPTY",
                    category=FindingCategory.SECTION_MAPPING,
                    target_path=f"markdown_content.{section_id}",
                    reason=f"Section wajib {section_id} tidak memiliki isi.",
                    required_action="Isi section dengan konten grounded yang tidak kosong.",
                    repairable=True,
                )
            )

    comparison_body = sections.get("related_work_comparison")
    if comparator_available:
        if comparison_body is None:
            findings.append(
                _finding(
                    code="REPORT_SECTION_MISSING",
                    category=FindingCategory.SECTION_MAPPING,
                    target_path="markdown_content.related_work_comparison",
                    reason="Section perbandingan paper wajib saat comparator tersedia.",
                    required_action="Tambahkan perbandingan grounded pada heading canonical/equivalent.",
                    repairable=True,
                )
            )
        elif not comparison_body:
            findings.append(
                _finding(
                    code="REPORT_SECTION_EMPTY",
                    category=FindingCategory.SECTION_MAPPING,
                    target_path="markdown_content.related_work_comparison",
                    reason="Section perbandingan paper tidak memiliki isi.",
                    required_action="Isi perbandingan dengan evidence comparator yang tersedia.",
                    repairable=True,
                )
            )
    elif not _NO_COMPARATOR_RE.search(markdown_content):
        findings.append(
            _finding(
                code="REPORT_COMPARATOR_NOTE_MISSING",
                category=FindingCategory.COMPLETENESS,
                target_path="markdown_content.related_work_comparison",
                reason="Run tanpa comparator harus menyatakan kondisi tersebut secara eksplisit.",
                required_action="Tambahkan explicit no-comparator note pada report.",
                repairable=True,
            )
        )
    return findings


class ReportQualityGate:
    """Validate, repair, and revalidate a report candidate before publish."""

    def __init__(
        self,
        semantic_checker: Optional[SemanticChecklistPort] = None,
        repairer: Optional[TargetedRepairPort] = None,
        max_repair_cycles: int = MAX_REPAIR_CYCLES,
    ) -> None:
        if max_repair_cycles < 0:
            raise ValueError("max_repair_cycles must not be negative")
        self._semantic_checker = semantic_checker
        self._repairer = repairer
        self._max_repair_cycles = max_repair_cycles

    def evaluate(
        self,
        candidate: ReportDraftOutput | Mapping[str, object],
        context: QualityGateContext,
        signal: Optional[CompressedSignalOutput | Mapping[str, object]] = None,
    ) -> QualityGateResult:
        """Run the ordered gate and return a result without persistence side effects."""
        current_candidate: ReportDraftOutput | Mapping[str, object] = candidate
        current_signal = signal
        repair_cycles = 0

        while True:
            typed_candidate, schema_findings = self._validate_candidate(current_candidate)
            if schema_findings:
                findings = schema_findings
                if self._can_repair(findings, repair_cycles):
                    current_candidate = self._repair(
                        typed_candidate, current_candidate, findings, repair_cycles
                    )
                    repair_cycles += 1
                    continue
                return self._terminal_result(
                    typed_candidate, findings, repair_cycles, current_signal
                )

            assert typed_candidate is not None
            findings = list(self._deterministic_findings(typed_candidate, context))
            if not any(f.hard_block for f in findings):
                findings.extend(self._signal_findings(current_signal))
            if not any(f.hard_block for f in findings) and self._semantic_checker:
                findings.extend(self._semantic_checker.evaluate(typed_candidate, context).findings)

            hard_blocks = [finding for finding in findings if finding.hard_block]
            repairable_errors = [
                finding
                for finding in findings
                if finding.severity == FindingSeverity.ERROR.value and finding.repairable
            ]
            if hard_blocks:
                return self._terminal_result(
                    typed_candidate, findings, repair_cycles, current_signal
                )
            if repairable_errors and self._can_repair(findings, repair_cycles):
                current_candidate = self._repair(
                    typed_candidate, typed_candidate, findings, repair_cycles
                )
                repair_cycles += 1
                continue
            if repairable_errors:
                return self._terminal_result(
                    typed_candidate, findings, repair_cycles, current_signal
                )

            partial = any(
                finding.code in {"COMPARATOR_MISSING", "FIGURE_EXTRACTION_PARTIAL"}
                for finding in findings
            )
            outcome = (
                QualityGateOutcome.PASSED_PARTIAL if partial else QualityGateOutcome.PASSED
            )
            quality = ReportQualityOutput(
                passed=True,
                findings=findings,
                evidence_coverage_status=self._evidence_status(typed_candidate, context),
            )
            typed_signal = self._typed_signal(current_signal)
            return QualityGateResult(
                outcome=outcome,
                candidate=typed_candidate,
                quality=quality,
                repair_cycles=repair_cycles,
                persist_allowed=True,
                signal=typed_signal,
            )

    def _validate_candidate(
        self, candidate: ReportDraftOutput | Mapping[str, object]
    ) -> tuple[Optional[ReportDraftOutput], list[QualityFinding]]:
        if isinstance(candidate, ReportDraftOutput):
            return candidate, []
        try:
            return ReportDraftOutput.model_validate(candidate), []
        except ValidationError as exc:
            findings = [
                _finding(
                    code="SCHEMA_INVALID",
                    category=FindingCategory.SCHEMA,
                    target_path=self._error_path(error.get("loc", ())) or "$",
                    reason="Candidate tidak memenuhi kontrak report-draft-output.",
                    required_action="Perbaiki field yang ditunjukkan lalu kirim ulang candidate.",
                    repairable=True,
                )
                for error in exc.errors()
            ]
            return None, findings

    def _deterministic_findings(
        self, candidate: ReportDraftOutput, context: QualityGateContext
    ) -> list[QualityFinding]:
        findings: list[QualityFinding] = []
        findings.extend(self._policy_findings(candidate))
        findings.extend(
            mandatory_section_findings(
                candidate.markdown_content,
                comparator_available=context.comparator_available,
            )
        )

        if not context.scope_valid:
            findings.append(
                _finding(
                    code="SCOPE_INVALID",
                    category=FindingCategory.SCOPE,
                    target_path="$",
                    reason="Candidate tidak berada dalam scope run yang tervalidasi.",
                    required_action="Hentikan publish dan gunakan scope run yang benar.",
                    hard_block=True,
                )
            )

        evidence_ids = set(context.evidence_by_id)
        if not candidate.source_evidence_refs:
            findings.append(
                _finding(
                    code="EVIDENCE_MISSING",
                    category=FindingCategory.GROUNDING,
                    target_path="source_evidence_refs",
                    reason="Report candidate tidak memiliki evidence reference.",
                    required_action="Tambahkan evidence reference yang berasal dari trusted manifest.",
                    hard_block=True,
                )
            )
        unknown_evidence = set(candidate.source_evidence_refs) - evidence_ids
        if unknown_evidence:
            findings.append(
                _finding(
                    code="EVIDENCE_UNKNOWN",
                    category=FindingCategory.GROUNDING,
                    target_path="source_evidence_refs",
                    reason="Candidate merujuk evidence yang tidak ada pada trusted manifest.",
                    required_action="Hapus atau ganti reference dengan evidence yang terdaftar.",
                    hard_block=True,
                )
            )
        for evidence_id, evidence in context.evidence_by_id.items():
            expected_hash = f"sha256:{sha256(evidence.quote.encode('utf-8')).hexdigest()}"
            if evidence.quote_hash != expected_hash:
                findings.append(
                    _finding(
                        code="EVIDENCE_HASH_MISMATCH",
                        category=FindingCategory.GROUNDING,
                        target_path=f"evidence_by_id.{evidence_id}.quote_hash",
                        reason="Hash quote pada trusted evidence tidak cocok dengan isi quote.",
                        required_action="Perbaiki manifest evidence sebelum menjalankan report.",
                        hard_block=True,
                    )
                )

        idea_refs = {
            reference
            for idea in candidate.implementation_ideas
            for reference in idea.basis_evidence_refs
        }
        if idea_refs - evidence_ids:
            findings.append(
                _finding(
                    code="IDEA_EVIDENCE_UNKNOWN",
                    category=FindingCategory.GROUNDING,
                    target_path="implementation_ideas[*].basis_evidence_refs",
                    reason="Implementation idea memakai evidence yang tidak terdaftar.",
                    required_action="Gunakan hanya evidence reference dari manifest.",
                    hard_block=True,
                )
            )

        figure_ids = {figure.figure_id for figure in candidate.rendered_figure_refs}
        unknown_figures = figure_ids - set(context.authorized_figure_ids)
        if unknown_figures:
            findings.append(
                _finding(
                    code="FIGURE_ID_UNAUTHORIZED",
                    category=FindingCategory.FIGURE,
                    target_path="rendered_figure_refs[*].figure_id",
                    reason="Candidate membuat atau merujuk figure ID di luar manifest renderer.",
                    required_action="Gunakan figure ID yang diterbitkan oleh ExtractFigures.",
                    hard_block=True,
                )
            )

        markdown_figures = set(_FIGURE_ID_RE.findall(candidate.markdown_content))
        unknown_markdown_figures = markdown_figures - set(context.authorized_figure_ids)
        if unknown_markdown_figures:
            findings.append(
                _finding(
                    code="FIGURE_REFERENCE_UNAUTHORIZED",
                    category=FindingCategory.FIGURE,
                    target_path="markdown_content",
                    reason="Markdown merujuk figure ID yang tidak diterbitkan oleh renderer.",
                    required_action="Hapus reference atau gunakan ID pada manifest figure.",
                    hard_block=True,
                )
            )

        for link in self._markdown_links(candidate.markdown_content):
            if any(marker in link.lower() for marker in _CODE_HOST_MARKERS):
                if link not in context.explicit_code_links:
                    findings.append(
                        _finding(
                            code="CODE_LINK_NOT_EXPLICIT",
                            category=FindingCategory.CODE_LINK,
                            target_path="markdown_content",
                            reason="Link repository terdeteksi tanpa deklarasi eksplisit dari paper.",
                            required_action="Hapus link atau masukkan URL yang benar-benar eksplisit di manifest.",
                            hard_block=True,
                        )
                    )

        if not context.comparator_available:
            findings.append(
                _finding(
                    code="COMPARATOR_MISSING",
                    category=FindingCategory.COMPLETENESS,
                    target_path="comparator",
                    reason="Tidak ada paper pembanding yang tersedia untuk run ini.",
                    required_action="Pertahankan report dengan status partial; jangan membuat comparator.",
                    severity=FindingSeverity.WARNING,
                )
            )
        return findings

    def _policy_findings(self, candidate: ReportDraftOutput) -> list[QualityFinding]:
        findings: list[QualityFinding] = []
        for pattern, label in _UNSAFE_MARKDOWN_PATTERNS:
            if pattern.search(candidate.markdown_content):
                findings.append(
                    _finding(
                        code="UNSAFE_MARKDOWN",
                        category=FindingCategory.SECURITY,
                        target_path="markdown_content",
                        reason=f"Markdown mengandung {label}.",
                        required_action="Hapus active content sebelum report dapat dipublish.",
                        hard_block=True,
                    )
                )
        for destination in self._markdown_links(candidate.markdown_content):
            if destination.startswith(("/", "\\", "file:")) or ".." in destination.split("?")[0]:
                findings.append(
                    _finding(
                        code="UNSAFE_MARKDOWN_LINK",
                        category=FindingCategory.SECURITY,
                        target_path="markdown_content",
                        reason="Link Markdown mengarah ke path lokal atau traversal.",
                        required_action="Gunakan URL http(s) yang aman atau hapus link.",
                        hard_block=True,
                    )
                )
        return findings

    def _signal_findings(
        self, signal: Optional[CompressedSignalOutput | Mapping[str, object]]
    ) -> list[QualityFinding]:
        if signal is None or isinstance(signal, CompressedSignalOutput):
            return []
        try:
            CompressedSignalOutput.model_validate(signal)
        except ValidationError:
            return [
                _finding(
                    code="SIGNAL_SCHEMA_INVALID",
                    category=FindingCategory.SCHEMA,
                    target_path="signal",
                    reason="Signal tidak memenuhi compressed-signal-output.",
                    required_action="Perbaiki signal sebelum atomic persist.",
                    hard_block=True,
                )
            ]
        return []

    @staticmethod
    def _typed_signal(
        signal: Optional[CompressedSignalOutput | Mapping[str, object]]
    ) -> Optional[CompressedSignalOutput]:
        if signal is None:
            return None
        if isinstance(signal, CompressedSignalOutput):
            return signal
        return CompressedSignalOutput.model_validate(signal)

    def _can_repair(self, findings: Sequence[QualityFinding], cycles: int) -> bool:
        return (
            cycles < self._max_repair_cycles
            and self._repairer is not None
            and any(finding.repairable for finding in findings)
            and not any(finding.hard_block for finding in findings)
        )

    def _repair(
        self,
        typed_candidate: Optional[ReportDraftOutput],
        raw_candidate: ReportDraftOutput | Mapping[str, object],
        findings: Sequence[QualityFinding],
        cycle: int,
    ) -> ReportDraftOutput | Mapping[str, object]:
        if typed_candidate is None:
            if isinstance(raw_candidate, ReportDraftOutput):
                typed_candidate = raw_candidate
            else:
                # A schema-invalid candidate cannot be safely targeted without a
                # typed baseline; the repair adapter receives a minimal model only
                # when it explicitly supports schema repair.
                typed_candidate = ReportDraftOutput.model_construct(
                    markdown_content=str(raw_candidate.get("markdown_content", ""))
                )
        assert self._repairer is not None
        return self._repairer.repair(
            RepairRequest(candidate=typed_candidate, findings=tuple(findings), cycle=cycle + 1)
        )

    def _terminal_result(
        self,
        candidate: Optional[ReportDraftOutput],
        findings: Sequence[QualityFinding],
        repair_cycles: int,
        signal: Optional[CompressedSignalOutput | Mapping[str, object]],
    ) -> QualityGateResult:
        quality = ReportQualityOutput(
            passed=False,
            findings=list(findings),
            evidence_coverage_status="missing" if not candidate else "partial",
        )
        typed_signal = signal if isinstance(signal, CompressedSignalOutput) else None
        return QualityGateResult(
            outcome=QualityGateOutcome.FAILED_TERMINAL,
            candidate=candidate,
            quality=quality,
            repair_cycles=repair_cycles,
            persist_allowed=False,
            signal=typed_signal,
        )

    @staticmethod
    def _evidence_status(
        candidate: ReportDraftOutput, context: QualityGateContext
    ) -> str:
        if not candidate.source_evidence_refs:
            return "missing"
        return "complete" if set(candidate.source_evidence_refs) <= set(context.evidence_by_id) else "partial"

    @staticmethod
    def _markdown_links(markdown: str) -> tuple[str, ...]:
        return tuple(match.group(1).strip("<>") for match in _MARKDOWN_LINK_RE.finditer(markdown))

    @staticmethod
    def _error_path(location: Sequence[object]) -> str:
        return ".".join(str(part) for part in location)


__all__ = [
    "FindingCategory",
    "FindingSeverity",
    "QualityGateContext",
    "QualityGateOutcome",
    "QualityGateResult",
    "RepairRequest",
    "ReportQualityGate",
    "SemanticChecklistPort",
    "SemanticChecklistResult",
    "TargetedRepairPort",
    "mandatory_section_findings",
]
