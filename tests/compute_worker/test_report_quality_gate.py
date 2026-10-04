"""Focused tests for the report quality gate."""

from hashlib import sha256

from contracts.report_schemas import EvidenceReference, ReportDraftOutput
from compute_worker.service.report_quality_gate import (
    QualityGateContext,
    QualityGateOutcome,
    RepairRequest,
    ReportQualityGate,
    SemanticChecklistResult,
)


def _evidence(evidence_id: str = "evidence-001") -> EvidenceReference:
    quote = "The method uses a bounded replay fixture."
    return EvidenceReference(
        evidence_id=evidence_id,
        source_id="arxiv:2401.12345v2",
        quote=quote,
        relation="supports",
        quote_hash=f"sha256:{sha256(quote.encode('utf-8')).hexdigest()}",
    )


def _context(**overrides) -> QualityGateContext:
    values = {
        "evidence_by_id": {"evidence-001": _evidence()},
        "authorized_figure_ids": frozenset({"figure-1"}),
        "explicit_code_links": frozenset(),
        "comparator_available": True,
        "scope_valid": True,
    }
    values.update(overrides)
    return QualityGateContext(**values)


def _report_markdown(*, comparator: bool = True, extra: str = "") -> str:
    """Bangun report kanonik lengkap dengan seluruh section wajib quality gate."""
    comparison = (
        "## Perbandingan Paper Sejenis\n\nPerbandingan grounded dengan evidence."
        if comparator
        else "## Perbandingan Paper Sejenis\n\nTidak ada paper pembanding yang tersedia."
    )
    sections = [
        "# Ringkasan Eksekutif",
        "Ringkasan singkat report.",
        "## Konteks dan Motivasi",
        "Konteks grounded.",
        "## Isi Kontribusi",
        "Isi kontribusi grounded.",
        comparison,
        "## Catatan Penutup",
        "Catatan penutup.",
    ]
    if extra:
        sections.append(extra)
    return "\n\n".join(sections)


def _candidate(markdown: str | None = None) -> ReportDraftOutput:
    return ReportDraftOutput(
        markdown_content=markdown if markdown is not None else _report_markdown(),
        source_evidence_refs=["evidence-001"],
    )


def test_valid_report_passes_quality_gate():
    result = ReportQualityGate().evaluate(_candidate(), _context())

    assert result.outcome is QualityGateOutcome.PASSED
    assert result.persist_allowed is True
    assert result.quality.passed is True
    assert result.quality.evidence_coverage_status == "complete"


def test_unauthorized_figure_is_hard_blocked():
    candidate = ReportDraftOutput(
        markdown_content="# Hasil\n\nfigure-9",
        rendered_figure_refs=[{"figure_id": "figure-9", "display_caption": "Hasil"}],
        source_evidence_refs=["evidence-001"],
    )

    result = ReportQualityGate().evaluate(candidate, _context())

    assert result.outcome is QualityGateOutcome.FAILED_TERMINAL
    assert result.persist_allowed is False
    assert any(f.code == "FIGURE_ID_UNAUTHORIZED" and f.hard_block for f in result.quality.findings)


def test_missing_evidence_is_hard_blocked():
    result = ReportQualityGate().evaluate(
        ReportDraftOutput(markdown_content="# Ringkasan\n\nTanpa evidence."),
        _context(),
    )

    assert result.outcome is QualityGateOutcome.FAILED_TERMINAL
    assert any(f.code == "EVIDENCE_MISSING" and f.hard_block for f in result.quality.findings)


def test_unknown_evidence_is_hard_blocked():
    candidate = ReportDraftOutput(
        markdown_content="# Ringkasan\n\nKlaim tanpa source.",
        source_evidence_refs=["evidence-invented"],
    )

    result = ReportQualityGate().evaluate(candidate, _context())

    assert result.outcome is QualityGateOutcome.FAILED_TERMINAL
    assert any(f.code == "EVIDENCE_UNKNOWN" and f.hard_block for f in result.quality.findings)


def test_evidence_quote_hash_mismatch_is_hard_blocked():
    invalid_evidence = _evidence().model_copy(update={"quote_hash": "sha256:" + "b" * 64})
    result = ReportQualityGate().evaluate(
        _candidate(), _context(evidence_by_id={"evidence-001": invalid_evidence})
    )

    assert result.outcome is QualityGateOutcome.FAILED_TERMINAL
    assert any(
        f.code == "EVIDENCE_HASH_MISMATCH" and f.hard_block
        for f in result.quality.findings
    )


def test_implicit_code_link_is_hard_blocked():
    result = ReportQualityGate().evaluate(
        _candidate("# Kode\n\n[repository](https://github.com/example/project)"),
        _context(),
    )

    assert result.outcome is QualityGateOutcome.FAILED_TERMINAL
    assert any(f.code == "CODE_LINK_NOT_EXPLICIT" for f in result.quality.findings)


def test_explicit_code_link_is_allowed():
    url = "https://github.com/example/project"
    result = ReportQualityGate().evaluate(
        _candidate(_report_markdown(extra=f"[repository]({url})")),
        _context(explicit_code_links=frozenset({url})),
    )

    assert result.outcome is QualityGateOutcome.PASSED


def test_invalid_signal_schema_blocks_publish():
    result = ReportQualityGate().evaluate(
        _candidate(), _context(), signal={"data": {"main_topic": "only one field"}}
    )

    assert result.outcome is QualityGateOutcome.FAILED_TERMINAL
    assert result.persist_allowed is False
    assert any(f.code == "SIGNAL_SCHEMA_INVALID" and f.hard_block for f in result.quality.findings)


def test_missing_comparator_is_allowed_as_partial():
    result = ReportQualityGate().evaluate(
        _candidate(_report_markdown(comparator=False)),
        _context(comparator_available=False),
    )

    assert result.outcome is QualityGateOutcome.PASSED_PARTIAL
    assert result.persist_allowed is True
    assert any(f.code == "COMPARATOR_MISSING" for f in result.quality.findings)


class _RepeatedSemanticFailure:
    def __init__(self) -> None:
        self.calls = 0

    def evaluate(self, candidate, context):
        self.calls += 1
        from contracts.report_schemas import QualityFinding

        return SemanticChecklistResult(
            findings=(
                QualityFinding(
                    finding_id="unsupported-claim",
                    code="UNSUPPORTED_CLAIM",
                    severity="error",
                    category="grounding",
                    target_path="markdown_content",
                    reason="Klaim belum memiliki evidence yang memadai.",
                    required_action="Hapus atau revisi klaim pada target section.",
                    repairable=True,
                ),
            )
        )


class _CountingRepairer:
    def __init__(self) -> None:
        self.requests: list[RepairRequest] = []

    def repair(self, request: RepairRequest):
        self.requests.append(request)
        return request.candidate


def test_repair_loop_is_capped_at_three_cycles():
    semantic = _RepeatedSemanticFailure()
    repairer = _CountingRepairer()
    result = ReportQualityGate(semantic, repairer).evaluate(_candidate(), _context())

    assert result.outcome is QualityGateOutcome.FAILED_TERMINAL
    assert result.persist_allowed is False
    assert result.repair_cycles == 3
    assert len(repairer.requests) == 3
    assert semantic.calls == 4


def test_unsafe_markdown_is_hard_blocked_before_semantic_check():
    semantic = _RepeatedSemanticFailure()
    result = ReportQualityGate(semantic).evaluate(
        _candidate("# Hasil\n\n<script>alert(1)</script>"), _context()
    )

    assert result.outcome is QualityGateOutcome.FAILED_TERMINAL
    assert any(f.code == "UNSAFE_MARKDOWN" and f.hard_block for f in result.quality.findings)
    assert semantic.calls == 0
