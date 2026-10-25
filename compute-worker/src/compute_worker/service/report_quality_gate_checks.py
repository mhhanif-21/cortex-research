"""Mixin pemeriksaan deterministik quality gate report."""

from __future__ import annotations

from hashlib import sha256
from typing import Mapping, Optional, Sequence

from pydantic import ValidationError

from contracts.report_schemas import (
    CompressedSignalOutput,
    QualityFinding,
    ReportDraftOutput,
    ReportQualityOutput,
)

from compute_worker.service.report_quality_gate_models import (
    FindingCategory,
    FindingSeverity,
    QualityGateContext,
    QualityGateInvariantError,
    QualityGateOutcome,
    QualityGateResult,
    RepairRequest,
)
from compute_worker.service.report_quality_gate_rules import (
    _CODE_HOST_MARKERS,
    _FIGURE_ID_RE,
    _MARKDOWN_LINK_RE,
    _UNSAFE_MARKDOWN_PATTERNS,
    _finding,
    mandatory_section_findings,
)


class _ReportQualityGateChecksMixin:
    """Implementasi pemeriksaan, sinyal, dan koordinasi repair report."""

    def _deterministic_findings(
        self, candidate: ReportDraftOutput, context: QualityGateContext
    ) -> list[QualityFinding]:
        """Mengumpulkan pelanggaran deterministik dari isi dan manifest laporan."""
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
        """Memeriksa kepatuhan laporan terhadap kebijakan kualitas dan sumber."""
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
        """Memvalidasi konsistensi compressed signal dengan artefak laporan."""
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
        """Memvalidasi payload sinyal menjadi model kontrak yang sesuai pipeline."""
        if signal is None:
            return None
        if isinstance(signal, CompressedSignalOutput):
            return signal
        return CompressedSignalOutput.model_validate(signal)

    def _can_repair(self, findings: Sequence[QualityFinding], cycles: int) -> bool:
        """Memeriksa apakah temuan masih dapat diperbaiki dalam budget attempt yang tersisa."""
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
        """Menjalankan satu perbaikan laporan dengan temuan dan budget yang tervalidasi."""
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
        if self._repairer is None:
            raise QualityGateInvariantError("repair requested without a configured repairer")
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
        """Membangun outcome terminal ketika quality gate tidak dapat dilanjutkan."""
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
        """Menentukan status kecukupan evidence dari manifest sumber terpercaya."""
        if not candidate.source_evidence_refs:
            return "missing"
        return "complete" if set(candidate.source_evidence_refs) <= set(context.evidence_by_id) else "partial"

    @staticmethod
    def _markdown_links(markdown: str) -> tuple[str, ...]:
        """Mengumpulkan tautan Markdown untuk pemeriksaan kebijakan URL laporan."""
        return tuple(match.group(1).strip("<>") for match in _MARKDOWN_LINK_RE.finditer(markdown))

    @staticmethod
    def _error_path(location: Sequence[object]) -> str:
        """Mengubah lokasi error validasi menjadi path temuan kualitas yang konsisten."""
        return ".".join(str(part) for part in location)
