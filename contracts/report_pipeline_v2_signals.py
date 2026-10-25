"""Kontrak sinyal dan ringkasan run untuk pipeline laporan v2."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from .report_pipeline_v2_base import (
    FALLBACK_ELIGIBLE_FAILURE_KINDS,
    FailureKind,
    PipelineStage,
    _require_non_blank,
    _require_non_blank_or_none,
    _require_non_blank_references,
)
from .validation import ContractBaseModel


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
        """Memvalidasi kesesuaian outcome dengan field sinyal yang diwajibkan."""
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
        """Memvalidasi cakupan model dan konsumsi budget pada hasil evaluasi."""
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
