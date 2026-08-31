"""Structured contracts for the HTML-only single-paper report pipeline.

These contracts are intentionally separate from the legacy report workflow.
They define data the model may return and safe provider lineage only; the
deterministic materializer, graph, persistence, and renderer are added in
later batches.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .validation import ContractBaseModel


PipelineStage = Literal[
    "daily_ranking",
    "inactivity_final_selection",
    "1a_content_plan",
    "1b_structure_plan",
    "3_write",
    "4_evaluate",
    "4b_repair",
    "5_signal",
]
FailureKind = Literal[
    "timeout",
    "http_408",
    "http_429",
    "http_5xx",
    "invalid_json",
    "schema_invalid",
    "truncated_output",
    "credential_unavailable",
    "approval_denied",
    "input_too_large",
    "provider_http_error",
    "network_error",
    "budget_exhausted",
    "model_unavailable",
    "configuration_error",
]

FALLBACK_ELIGIBLE_FAILURE_KINDS: frozenset[str] = frozenset(
    {
        "timeout",
        "http_408",
        "http_429",
        "http_5xx",
        "invalid_json",
        "schema_invalid",
        "truncated_output",
    }
)

_STRUCTURAL_MARKER = re.compile(r"(?m)^\s*(?:#{1,6}\s|<!--|!\[|<\/?h[1-6][\s>])")
_ENGLISH_COMMON_WORDS = frozenset(
    {
        "the",
        "and",
        "that",
        "this",
        "with",
        "from",
        "for",
        "are",
        "was",
        "were",
        "method",
        "results",
        "paper",
        "study",
        "shows",
        "using",
        "into",
    }
)
_INDONESIAN_COMMON_WORDS = frozenset(
    {
        "dan",
        "yang",
        "untuk",
        "dengan",
        "pada",
        "dari",
        "ini",
        "dalam",
        "metode",
        "hasil",
        "penelitian",
        "menunjukkan",
        "sebagai",
        "oleh",
        "atau",
        "karena",
    }
)


def _require_non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("value must not be blank")
    return value


def _require_non_blank_or_none(value: str | None) -> str | None:
    if value is None:
        return None
    return _require_non_blank(value)


def _validate_reference_values(values: list[str]) -> list[str]:
    for value in values:
        _require_non_blank(value)
    return values


def _require_non_blank_references(values: list[str]) -> list[str]:
    if not values:
        raise ValueError("at least one reference is required")
    for value in values:
        _require_non_blank(value)
    return values


class ContentPlanFinding(ContractBaseModel):
    """A concise source-grounded finding, never hidden reasoning."""

    finding_id: str = Field(min_length=1)
    source_section_ids: list[str] = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1)
    summary: str = Field(min_length=1)

    _validate_text = field_validator("finding_id", "summary")(_require_non_blank)
    _validate_sections = field_validator("source_section_ids")(_require_non_blank_references)
    _validate_evidence = field_validator("evidence_refs")(_require_non_blank_references)


class VisualPlanDecision(ContractBaseModel):
    """A selected, source-grounded visual without a generated asset."""

    visual_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1)

    _validate_text = field_validator("visual_id", "reason")(_require_non_blank)
    _validate_evidence = field_validator("evidence_refs")(_require_non_blank_references)


class ContentPlanOutput(ContractBaseModel):
    """The first analytical plan for one normalized paper."""

    schema_id: Literal["research-content-plan"] = "research-content-plan"
    schema_version: Literal["2.0"] = "2.0"
    key_findings: list[ContentPlanFinding] = Field(min_length=1)
    visual_plan: list[VisualPlanDecision] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> "ContentPlanOutput":
        finding_ids = [item.finding_id for item in self.key_findings]
        visual_ids = [item.visual_id for item in self.visual_plan]
        if len(finding_ids) != len(set(finding_ids)):
            raise ValueError("key_findings must use unique finding_id values")
        if len(visual_ids) != len(set(visual_ids)):
            raise ValueError("visual_plan must use unique visual_id values")
        return self


class VisualPlacement(ContractBaseModel):
    """Placement intent for one source-manifest visual."""

    visual_id: str = Field(min_length=1)
    placement_intent: str = Field(min_length=1)
    needs_interpretation: bool

    _validate_text = field_validator("visual_id", "placement_intent")(_require_non_blank)


class StructurePlanSection(ContractBaseModel):
    """A source-preserving placement plan for one reportable section."""

    source_section_id: str = Field(min_length=1)
    heading: str = Field(min_length=1)
    heading_level: int = Field(ge=2, le=6)
    section_kind: Literal["content_section", "container_only"]
    purpose_id: str = Field(min_length=1)
    key_point_ids: list[str] = Field(default_factory=list)
    visual_placements: list[VisualPlacement] = Field(default_factory=list)

    _validate_text = field_validator("source_section_id", "heading", "purpose_id")(
        _require_non_blank
    )
    _validate_points = field_validator("key_point_ids")(_validate_reference_values)

    @model_validator(mode="after")
    def _container_has_no_generated_content(self) -> "StructurePlanSection":
        if self.section_kind == "container_only" and (
            self.key_point_ids or self.visual_placements
        ):
            raise ValueError("container_only sections cannot have points or visual placements")
        if self.section_kind == "content_section" and not self.key_point_ids:
            raise ValueError("content_section sections require at least one key point")
        return self


class StructurePlanOutput(ContractBaseModel):
    """A source-order-preserving outline; source comparison stages are absent."""

    schema_id: Literal["research-structure-plan"] = "research-structure-plan"
    schema_version: Literal["2.0"] = "2.0"
    heading_policy: Literal["source_english_exact"] = "source_english_exact"
    report_sections: list[StructurePlanSection] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_sections_and_visuals(self) -> "StructurePlanOutput":
        section_ids = [item.source_section_id for item in self.report_sections]
        visual_ids = [
            placement.visual_id
            for section in self.report_sections
            for placement in section.visual_placements
        ]
        if len(section_ids) != len(set(section_ids)):
            raise ValueError("report_sections must use unique source_section_id values")
        if len(visual_ids) != len(set(visual_ids)):
            raise ValueError("a visual may have only one planned placement")
        return self


class VisualLead(ContractBaseModel):
    """Indonesian explanatory lead for one approved visual."""

    visual_id: str = Field(min_length=1)
    lead_indonesian: str = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1)

    _validate_text = field_validator("visual_id", "lead_indonesian")(_require_non_blank)
    _validate_evidence = field_validator("evidence_refs")(_require_non_blank_references)


def _validate_body_text(value: str) -> str:
    if _STRUCTURAL_MARKER.search(value):
        raise ValueError("writer prose cannot contain headings, HTML, or visual markers")
    words = re.findall(r"[A-Za-zÀ-ÿ]+", value.casefold())
    english = sum(word in _ENGLISH_COMMON_WORDS for word in words)
    indonesian = sum(word in _INDONESIAN_COMMON_WORDS for word in words)
    if english >= 3 and english > indonesian:
        raise ValueError("writer prose must be Indonesian-dominant")
    return value


class SectionBody(ContractBaseModel):
    """The only prose/visual-lead payload a writer may return."""

    source_section_id: str = Field(min_length=1)
    prose_indonesian: str
    visual_leads: list[VisualLead] = Field(default_factory=list)
    evidence_refs: list[str] = Field(min_length=1)

    _validate_section = field_validator("source_section_id")(_require_non_blank)
    _validate_prose = field_validator("prose_indonesian")(_validate_body_text)
    _validate_evidence = field_validator("evidence_refs")(_require_non_blank_references)

    @model_validator(mode="after")
    def _unique_visual_leads(self) -> "SectionBody":
        visual_ids = [lead.visual_id for lead in self.visual_leads]
        if len(visual_ids) != len(set(visual_ids)):
            raise ValueError("section body cannot repeat visual leads")
        return self


class SectionBodiesOutput(ContractBaseModel):
    """Writer response without title, heading, Markdown, HTML, or markers."""

    schema_id: Literal["report-section-bodies"] = "report-section-bodies"
    schema_version: Literal["2.0"] = "2.0"
    section_bodies: list[SectionBody] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_sections(self) -> "SectionBodiesOutput":
        section_ids = [body.source_section_id for body in self.section_bodies]
        if len(section_ids) != len(set(section_ids)):
            raise ValueError("section_bodies must use unique source_section_id values")
        return self


class QualityFindingV2(ContractBaseModel):
    """A safe quality finding, without model chain-of-thought."""

    finding_id: str = Field(min_length=1)
    code: str = Field(min_length=1)
    severity: Literal["error", "warning"]
    category: Literal[
        "hierarchy",
        "section_mapping",
        "language",
        "visual",
        "grounding",
        "render",
        "policy",
        "schema",
        "other",
    ]
    message: str = Field(min_length=1)
    repairable_section_ids: list[str] = Field(default_factory=list)

    _validate_text = field_validator("finding_id", "code", "message")(_require_non_blank)
    _validate_targets = field_validator("repairable_section_ids")(_validate_reference_values)


class QualityResultOutput(ContractBaseModel):
    """Separate deterministic and evaluator quality outcomes."""

    schema_id: Literal["research-report-quality"] = "research-report-quality"
    schema_version: Literal["2.0"] = "2.0"
    passed: bool
    deterministic_findings: list[QualityFindingV2] = Field(default_factory=list)
    evaluator_findings: list[QualityFindingV2] = Field(default_factory=list)
    materialized_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _passing_result_has_no_errors(self) -> "QualityResultOutput":
        has_error = any(
            finding.severity == "error"
            for finding in (*self.deterministic_findings, *self.evaluator_findings)
        )
        if self.passed and has_error:
            raise ValueError("a passing quality result cannot contain an error finding")
        if not self.passed and not has_error:
            raise ValueError("a failed quality result requires an error finding")
        return self


class ResearchSignalData(ContractBaseModel):
    """A concise source-grounded signal produced only after final quality pass."""

    main_topic: str = Field(min_length=1)
    problem_addressed: str = Field(min_length=1)
    approach: str = Field(min_length=1)
    results: str = Field(min_length=1)
    remaining_gap: str | None = None

    _validate_text = field_validator(
        "main_topic", "problem_addressed", "approach", "results", "remaining_gap"
    )(_require_non_blank_or_none)


class ResearchSignalOutput(ContractBaseModel):
    """Versioned safe signal with explicit source evidence."""

    schema_id: Literal["research-compressed-signal"] = "research-compressed-signal"
    schema_version: Literal["2.0"] = "2.0"
    data: ResearchSignalData
    evidence_refs: list[str] = Field(min_length=1)

    _validate_evidence = field_validator("evidence_refs")(_require_non_blank_references)


class ProviderAttemptArtifact(ContractBaseModel):
    """Redacted outcome for one provider request; raw output is never stored here."""

    stage: PipelineStage
    model: str = Field(min_length=1)
    request_number: int = Field(ge=1)
    timeout_seconds: float = Field(gt=0)
    status: Literal["succeeded", "fallback_eligible_failure", "fatal_failure"]
    failure_kind: FailureKind | None = None
    http_status: int | None = Field(default=None, ge=100, le=599)
    latency_ms: int = Field(ge=0)
    output_hash: str | None = Field(default=None, pattern=r"^sha256:[0-9a-f]{64}$")
    safe_raw_output_ref: str | None = None
    schema_result: Literal[
        "passed",
        "not_attempted",
        "invalid_json",
        "schema_invalid",
        "truncated",
    ]

    _validate_model = field_validator("model")(_require_non_blank)
    _validate_raw_ref = field_validator("safe_raw_output_ref")(_require_non_blank_or_none)

    @model_validator(mode="after")
    def _validate_outcome(self) -> "ProviderAttemptArtifact":
        if self.status == "succeeded":
            if self.failure_kind is not None or self.http_status is not None:
                raise ValueError("successful attempts cannot have a failure or HTTP status")
            if self.schema_result != "passed" or self.output_hash is None:
                raise ValueError("successful attempts require passed schema and output hash")
        else:
            if self.failure_kind is None:
                raise ValueError("failed attempts require a failure kind")
            is_fallback = self.failure_kind in FALLBACK_ELIGIBLE_FAILURE_KINDS
            if self.status == "fallback_eligible_failure" and not is_fallback:
                raise ValueError("failure kind is not eligible for model fallback")
            if self.status == "fatal_failure" and is_fallback:
                raise ValueError("fallback-eligible failure cannot be marked fatal")
        return self


class PipelineRunSummary(ContractBaseModel):
    """Safe per-run model and provider-accounting summary."""

    schema_id: Literal["report-pipeline-summary"] = "report-pipeline-summary"
    schema_version: Literal["2.0"] = "2.0"
    pipeline_version: Literal["html_single_paper_v2"] = "html_single_paper_v2"
    terminal_outcome: Literal[
        "succeeded",
        "source_rejected",
        "failed_provider",
        "failed_budget",
        "failed_quality",
    ]
    executed_stages: list[PipelineStage] = Field(default_factory=list)
    skipped_stages: dict[PipelineStage, str] = Field(default_factory=dict)
    effective_models: dict[PipelineStage, str] = Field(default_factory=dict)
    provider_requests_used: int = Field(ge=0)
    provider_request_cap: int = Field(gt=0)
    attempts: list[ProviderAttemptArtifact] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_model_coverage_and_budget(self) -> "PipelineRunSummary":
        if len(self.executed_stages) != len(set(self.executed_stages)):
            raise ValueError("executed_stages must not repeat a stage")
        if set(self.executed_stages) & set(self.skipped_stages):
            raise ValueError("a stage cannot be both executed and skipped")
        if set(self.effective_models) != set(self.executed_stages):
            raise ValueError("every executed stage requires exactly one effective model")
        for model in self.effective_models.values():
            _require_non_blank(model)
        if self.provider_requests_used != len(self.attempts):
            raise ValueError("provider_requests_used must equal the recorded provider attempts")
        if self.provider_requests_used > self.provider_request_cap:
            raise ValueError("provider request cap exceeded")
        if any(attempt.stage not in self.executed_stages for attempt in self.attempts):
            raise ValueError("attempt stages must be executed stages")
        return self


__all__ = [
    "ContentPlanFinding",
    "ContentPlanOutput",
    "FALLBACK_ELIGIBLE_FAILURE_KINDS",
    "FailureKind",
    "PipelineRunSummary",
    "PipelineStage",
    "ProviderAttemptArtifact",
    "QualityFindingV2",
    "QualityResultOutput",
    "ResearchSignalData",
    "ResearchSignalOutput",
    "SectionBodiesOutput",
    "SectionBody",
    "StructurePlanOutput",
    "StructurePlanSection",
    "VisualLead",
    "VisualPlacement",
    "VisualPlanDecision",
]
