"""
Versioned structured-output contracts for the report workflow.

This module is shared by Core and Compute Worker. It contains schemas only:
provider clients, persistence, and quality-gate policy remain outside the
contracts package. Technical identifiers stay English while report content may
be Indonesian, as required by AID-004/AID-005 and BIZ-015.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import Field, field_validator

from .validation import ContractBaseModel


SchemaVersion = Literal["1.0"]
HashValue = str


def _require_non_blank(value: str) -> str:
    """Reject whitespace-only identifiers and content while preserving input text."""
    if not value.strip():
        raise ValueError("value must not be blank")
    return value


class EvidenceReference(ContractBaseModel):
    """A source-grounded quote that can be independently verified."""

    evidence_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    source_section: Optional[str] = None
    relation: Literal["supports", "contradicts", "context"]
    quote_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")

    _validate_text = field_validator(
        "evidence_id", "source_id", "quote", "quote_hash", mode="after"
    )(_require_non_blank)


class RenderedFigureReference(ContractBaseModel):
    """A renderer-owned figure reference; the model cannot invent the asset ID."""

    figure_id: str = Field(min_length=1)
    display_caption: str = Field(min_length=1)

    _validate_text = field_validator(
        "figure_id", "display_caption", mode="after"
    )(_require_non_blank)


class ImplementationIdea(ContractBaseModel):
    """An optional, evidence-bounded idea clearly separated from paper findings."""

    application_context: Literal["education", "security", "finance", "research", "other"]
    idea: str = Field(min_length=1)
    basis_evidence_refs: list[str] = Field(min_length=1)
    safety_note: str = Field(min_length=1)

    _validate_text = field_validator("idea", "safety_note", mode="after")(_require_non_blank)


class ReportDraftOutput(ContractBaseModel):
    """Markdown candidate produced by the report-writing stage."""

    schema_id: Literal["report-draft-output"] = "report-draft-output"
    schema_version: SchemaVersion = "1.0"
    markdown_content: str = Field(min_length=1)
    rendered_figure_refs: list[RenderedFigureReference] = Field(default_factory=list)
    implementation_ideas: list[ImplementationIdea] = Field(default_factory=list)
    source_evidence_refs: list[str] = Field(default_factory=list)

    _validate_markdown = field_validator("markdown_content", mode="after")(_require_non_blank)


class QualityFinding(ContractBaseModel):
    """Deterministic or semantic quality finding attached to a candidate output."""

    finding_id: str = Field(min_length=1)
    code: str = Field(default="QUALITY_UNSPECIFIED", min_length=1)
    severity: Literal["error", "warning"]
    category: Literal[
        "schema",
        "security",
        "scope",
        "grounding",
        "figure",
        "code_link",
        "completeness",
        "section_mapping",
        "language",
        "repetition",
        "policy",
        "budget",
        "persistence",
        "mapping",
        "other",
    ]
    target_path: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    required_action: str = Field(min_length=1)
    repairable: bool = False
    hard_block: bool = False

    _validate_text = field_validator(
        "finding_id", "code", "target_path", "reason", "required_action", mode="after"
    )(_require_non_blank)


class ReportQualityOutput(ContractBaseModel):
    """Versioned result of report quality checks before signal generation."""

    schema_id: Literal["report-quality-output"] = "report-quality-output"
    schema_version: SchemaVersion = "1.0"
    passed: bool
    findings: list[QualityFinding] = Field(default_factory=list)
    evidence_coverage_status: Literal["complete", "partial", "missing"]


class CompressedSignalData(ContractBaseModel):
    """The five compact signal fields used by later weekly/monthly synthesis."""

    main_topic: str = Field(min_length=1)
    problem_addressed: str = Field(min_length=1)
    approach: str = Field(min_length=1)
    results: str = Field(min_length=1)
    remaining_gap: Optional[str] = None

    _validate_text = field_validator(
        "main_topic", "problem_addressed", "approach", "results", mode="after"
    )(_require_non_blank)

    @field_validator("remaining_gap", mode="after")
    @classmethod
    def allow_null_or_non_blank(cls, value: Optional[str]) -> Optional[str]:
        """A missing gap is valid; a present gap must contain meaningful text."""
        if value is not None:
            return _require_non_blank(value)
        return None


class SignalQuality(ContractBaseModel):
    """Validation metadata attached to a compressed signal."""

    validation_status: Literal["passed", "failed", "partial"]
    grounding_status: Literal["passed", "failed", "partial"]


class CompressedSignalOutput(ContractBaseModel):
    """Versioned signal output generated after report quality validation."""

    schema_id: Literal["compressed-signal-output"] = "compressed-signal-output"
    schema_version: SchemaVersion = "1.0"
    data: CompressedSignalData
    evidence_refs: list[str] = Field(default_factory=list)
    quality: SignalQuality


class ProducerMetadata(ContractBaseModel):
    """Versioned producer identity without raw prompt or protected payloads."""

    node_id: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    model_provider: str = Field(min_length=1)
    model_version: str = Field(min_length=1)

    _validate_text = field_validator(
        "node_id", "prompt_version", "model_provider", "model_version", mode="after"
    )(_require_non_blank)


class LineageMetadata(ContractBaseModel):
    """Run and hash metadata used for replay, audit, and deduplication."""

    run_id: UUID
    job_id: UUID
    input_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    output_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")


class CanonicalReportEnvelope(ContractBaseModel):
    """Atomic report envelope; publication requires a complete validated outcome."""

    schema_id: Literal["research-plan-output", "report-draft-output"]
    schema_version: SchemaVersion = "1.0"
    status: Literal["complete"]
    data: ReportDraftOutput
    evidence_refs: list[EvidenceReference] = Field(min_length=1)
    producer: ProducerMetadata
    lineage: LineageMetadata
    quality: ReportQualityOutput


class CanonicalSignalEnvelope(ContractBaseModel):
    """Atomic signal envelope linked to the same report run as the report."""

    schema_id: Literal["compressed-signal-output"] = "compressed-signal-output"
    schema_version: SchemaVersion = "1.0"
    status: Literal["complete"]
    data: CompressedSignalData
    evidence_refs: list[EvidenceReference] = Field(min_length=1)
    producer: ProducerMetadata
    lineage: LineageMetadata
    quality: SignalQuality


__all__ = [
    "CanonicalReportEnvelope",
    "CanonicalSignalEnvelope",
    "CompressedSignalData",
    "CompressedSignalOutput",
    "EvidenceReference",
    "ImplementationIdea",
    "LineageMetadata",
    "ProducerMetadata",
    "QualityFinding",
    "ReportDraftOutput",
    "ReportQualityOutput",
    "RenderedFigureReference",
    "SignalQuality",
]
