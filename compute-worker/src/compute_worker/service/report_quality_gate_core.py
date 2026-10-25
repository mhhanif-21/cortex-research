"""Koordinator quality gate report dengan repair terbatas."""

from __future__ import annotations

from typing import Mapping, Optional

from pydantic import ValidationError

from contracts.report_schemas import (
    CompressedSignalOutput,
    QualityFinding,
    ReportDraftOutput,
    ReportQualityOutput,
)

from compute_worker.domain.report_run import MAX_REPAIR_CYCLES
from compute_worker.service.report_quality_gate_checks import _ReportQualityGateChecksMixin
from compute_worker.service.report_quality_gate_models import (
    FindingCategory,
    FindingSeverity,
    QualityGateContext,
    QualityGateInvariantError,
    QualityGateOutcome,
    QualityGateResult,
    SemanticChecklistPort,
    TargetedRepairPort,
)
from compute_worker.service.report_quality_gate_rules import _finding


class ReportQualityGate(_ReportQualityGateChecksMixin):
    """Validate, repair, and revalidate a report candidate before publish."""

    def __init__(
        self,
        semantic_checker: Optional[SemanticChecklistPort] = None,
        repairer: Optional[TargetedRepairPort] = None,
        max_repair_cycles: int = MAX_REPAIR_CYCLES,
    ) -> None:
        """Mengikat semantic_checker, repairer, max_repair_cycles untuk operasi ReportQualityGate."""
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

            if not isinstance(typed_candidate, ReportDraftOutput):
                raise QualityGateInvariantError("validated candidate is missing despite no schema findings")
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
        """Memvalidasi struktur kandidat laporan sebelum menjalankan seluruh pemeriksaan kualitas."""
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
