"""Kontrak antara AID-004 kanonik untuk graf state laporan."""

from __future__ import annotations

from typing import Generic, Literal, Optional, TypeVar

from pydantic import Field, field_validator

from .report_schemas import EvidenceReference
from .validation import ContractBaseModel


SchemaVersion = Literal["1.0"]
_PayloadT = TypeVar("_PayloadT")


def _text(value: str) -> str:
    """Mengambil teks tidak kosong dari pemetaan payload workflow laporan."""
    if not value.strip():
        raise ValueError("value must not be blank")
    return value


class WorkflowProducer(ContractBaseModel):
    """Mendeskripsikan produsen keluaran node workflow beserta versi prompt dan modelnya."""

    node_id: str = Field(min_length=1)
    prompt_id: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    model_version: str = Field(min_length=1)

    _validate_text = field_validator(
        "node_id", "prompt_id", "prompt_version", "provider", "model_version", mode="after"
    )(_text)


class WorkflowLineage(ContractBaseModel):
    """Mencatat jejak hash masukan dan keluaran serta identitas run dan job."""

    # JSON provider output carries UUIDs as strings; strict contract validation
    # still requires non-empty identifiers and the graph checks exact equality.
    run_id: str = Field(min_length=36)
    job_id: str = Field(min_length=36)
    input_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    output_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")


class WorkflowQuality(ContractBaseModel):
    """Merangkum status validasi dan grounding beserta daftar kode temuan."""

    validation_status: Literal["passed", "failed", "partial"]
    grounding_status: Literal["passed", "failed", "partial"]
    finding_codes: list[str] = Field(default_factory=list)


class CanonicalWorkflowEnvelope(ContractBaseModel, Generic[_PayloadT]):
    """AID-004 envelope shared by every intermediate state."""

    schema_id: str = Field(min_length=1)
    schema_version: SchemaVersion = "1.0"
    status: Literal["complete", "partial", "rejected"]
    data: _PayloadT
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    producer: WorkflowProducer
    lineage: WorkflowLineage
    quality: WorkflowQuality


class ReportSection(ContractBaseModel):
    """Merepresentasikan satu bagian laporan beserta tipe konten dan referensi bukti."""

    section_id: str = Field(min_length=1)
    content_type: Literal["text", "list", "table", "figure"]
    content: str = Field(min_length=1)
    source_heading: Optional[str] = None
    related_figure_ids: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)

    _validate_text = field_validator("section_id", "content", mode="after")(_text)


class OtherSection(ContractBaseModel):
    """Merepresentasikan bagian laporan tambahan di luar struktur bagian utama."""

    content: str = Field(min_length=1)
    evidence_refs: list[str] = Field(default_factory=list)

    _validate_text = field_validator("content", mode="after")(_text)


class SignalPlan(ContractBaseModel):
    """Merangkum sinyal inti paper berupa topik, masalah, pendekatan, dan hasil."""

    main_topic: str = Field(min_length=1)
    problem_addressed: str = Field(min_length=1)
    approach: str = Field(min_length=1)
    results: str = Field(min_length=1)
    remaining_gap: Optional[str] = None

    _validate_text = field_validator(
        "main_topic", "problem_addressed", "approach", "results", mode="after"
    )(_text)


class ClassificationInput(ContractBaseModel):
    """Menampung tag kedua dimensi klasifikasi beserta versi templatnya."""

    dimension_1_tags: list[str] = Field(default_factory=list)
    dimension_2_tags: list[str] = Field(default_factory=list)
    template_version: str = Field(min_length=1)

    _validate_text = field_validator("template_version", mode="after")(_text)


class ResearchPlanOutput(ContractBaseModel):
    """Keluaran node rencana riset yang memuat bagian laporan dan rencana sinyal."""

    schema_id: Literal["research-plan-output"] = "research-plan-output"
    schema_version: SchemaVersion = "1.0"
    problem_statement: str = Field(min_length=1)
    method_or_approach: str = Field(min_length=1)
    sections: list[ReportSection] = Field(min_length=1)
    other: list[OtherSection] = Field(default_factory=list)
    code_link: Optional[str] = None
    signal_plan: SignalPlan
    classification_input: ClassificationInput

    _validate_text = field_validator(
        "problem_statement", "method_or_approach", mode="after"
    )(_text)


class SearchKeywordOutput(ContractBaseModel):
    """Keluaran node pencarian kata kunci yang memuat kata luas dan sempit."""

    schema_id: Literal["search-keyword-output"] = "search-keyword-output"
    schema_version: SchemaVersion = "1.0"
    broad_keywords: list[str] = Field(min_length=1, max_length=8)
    narrow_keywords: list[str] = Field(min_length=1, max_length=8)
    source_evidence_refs: list[str] = Field(min_length=1)

    @field_validator("broad_keywords", "narrow_keywords", "source_evidence_refs", mode="after")
    @classmethod
    def validate_keywords(cls, values: list[str]) -> list[str]:
        """Memvalidasi setiap kata kunci dan referensi bukti agar tidak kosong."""

        return [_text(value) for value in values]


class CandidateFilterOutput(ContractBaseModel):
    """Keluaran penyaringan kandidat beserta status dan alasan keputusannya."""

    schema_id: Literal["candidate-filter-output"] = "candidate-filter-output"
    schema_version: SchemaVersion = "1.0"
    candidate_id: str = Field(min_length=1)
    status: Literal["accepted", "rejected_irrelevant", "rejected_duplicate"]
    reason: str = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1)

    _validate_text = field_validator("candidate_id", "reason", mode="after")(_text)


class TradeoffDimension(ContractBaseModel):
    """Mendeskripsikan satu dimensi perbandingan antara paper utama dan pembanding."""

    aspect: str = Field(min_length=1)
    main_paper: str = Field(min_length=1)
    comparator_paper: str = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1)

    _validate_text = field_validator(
        "aspect", "main_paper", "comparator_paper", mode="after"
    )(_text)


class TradeoffOutput(ContractBaseModel):
    """Keluaran analisis tradeoff yang memuat keputusan lanjut dan dimensi perbandingan."""

    schema_id: Literal["tradeoff-output"] = "tradeoff-output"
    schema_version: SchemaVersion = "1.0"
    candidate_id: str = Field(min_length=1)
    decision_to_continue: bool
    comparison_basis: str = Field(min_length=1)
    comparison_dimensions: list[TradeoffDimension] = Field(min_length=1, max_length=8)
    other_notes: Optional[str] = None
    evidence_refs: list[str] = Field(min_length=1)

    _validate_text = field_validator("candidate_id", "comparison_basis", mode="after")(_text)


__all__ = [
    "CanonicalWorkflowEnvelope",
    "CandidateFilterOutput",
    "ClassificationInput",
    "OtherSection",
    "ReportSection",
    "ResearchPlanOutput",
    "SearchKeywordOutput",
    "SignalPlan",
    "TradeoffDimension",
    "TradeoffOutput",
    "WorkflowLineage",
    "WorkflowProducer",
    "WorkflowQuality",
]
