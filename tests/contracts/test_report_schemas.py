"""Contract tests for S5-T04 structured report and signal schemas."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from contracts.report_schemas import (
    CanonicalReportEnvelope,
    CompressedSignalData,
    CompressedSignalOutput,
    EvidenceReference,
    LineageMetadata,
    ProducerMetadata,
    ReportDraftOutput,
    ReportQualityOutput,
    SignalQuality,
)


def _hash(char: str = "a") -> str:
    return f"sha256:{char * 64}"


def _evidence() -> EvidenceReference:
    return EvidenceReference(
        evidence_id="evidence-001",
        source_id="arxiv:2401.12345v2",
        quote="The method uses a bounded replay fixture.",
        source_section="3.1 Method",
        relation="supports",
        quote_hash=_hash(),
    )


def _producer() -> ProducerMetadata:
    return ProducerMetadata(
        node_id="write_report",
        prompt_version="prompt-report-1.0",
        model_provider="gemini",
        model_version="configured-model",
    )


def _lineage() -> LineageMetadata:
    return LineageMetadata(
        run_id=uuid4(),
        job_id=uuid4(),
        input_hash=_hash("b"),
        output_hash=_hash("c"),
    )


def test_valid_compressed_signal_accepts_nullable_remaining_gap():
    """TC-001/TC-002: all five fields are required; remaining_gap may be null."""
    signal = CompressedSignalData(
        main_topic="Replayable report generation",
        problem_addressed="Provider output must remain deterministic",
        approach="Use typed schemas and fixed fixtures",
        results="Invalid output is rejected before persistence",
        remaining_gap=None,
    )

    assert signal.remaining_gap is None


def test_missing_markdown_is_rejected():
    """TC-003: an empty Markdown source artifact cannot be a report candidate."""
    with pytest.raises(ValidationError, match="markdown_content"):
        ReportDraftOutput(markdown_content="   ")


@pytest.mark.parametrize("missing_field", ["source_id", "quote", "quote_hash"])
def test_evidence_requires_source_quote_and_hash(missing_field: str):
    """TC-004: page-number-only or incomplete evidence is not accepted."""
    payload = {
        "evidence_id": "evidence-001",
        "source_id": "arxiv:2401.12345v2",
        "quote": "A source-grounded quote.",
        "relation": "supports",
        "quote_hash": _hash(),
    }
    payload[missing_field] = ""

    with pytest.raises(ValidationError):
        EvidenceReference(**payload)


def test_invalid_quote_hash_is_rejected():
    with pytest.raises(ValidationError, match="quote_hash"):
        EvidenceReference(
            evidence_id="evidence-001",
            source_id="arxiv:2401.12345v2",
            quote="A source-grounded quote.",
            relation="supports",
            quote_hash="page-4",
        )


def test_report_envelope_is_versioned_and_exports_schema_metadata():
    """AC-001: typed envelope exposes stable schema/version metadata for providers and CI."""
    report = CanonicalReportEnvelope(
        schema_id="report-draft-output",
        status="complete",
        data=ReportDraftOutput(markdown_content="# Ringkasan\n\nIsi report."),
        evidence_refs=[_evidence()],
        producer=_producer(),
        lineage=_lineage(),
        quality=ReportQualityOutput(
            passed=True,
            evidence_coverage_status="complete",
        ),
    )

    schema = CanonicalReportEnvelope.model_json_schema()

    assert report.schema_version == "1.0"
    assert schema["properties"]["schema_version"]["default"] == "1.0"
    assert "data" in schema["required"]
    assert "evidence_refs" in schema["required"]


def test_signal_output_keeps_quality_and_uses_versioned_schema_id():
    signal = CompressedSignalOutput(
        data=CompressedSignalData(
            main_topic="Structured contracts",
            problem_addressed="Unvalidated output can be published",
            approach="Validate before atomic persistence",
            results="The signal is rejected when malformed",
            remaining_gap=None,
        ),
        evidence_refs=["evidence-001"],
        quality=SignalQuality(validation_status="passed", grounding_status="passed"),
    )

    assert signal.schema_id == "compressed-signal-output"
    assert signal.quality.validation_status == "passed"
