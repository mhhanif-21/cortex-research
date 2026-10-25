"""Kontrak evaluasi kualitas untuk pipeline laporan v2."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from .report_pipeline_v2_base import (
    _require_non_blank,
    _validate_reference_values,
)
from .validation import ContractBaseModel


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
        """Menolak hasil kualitas berstatus lulus yang masih memuat temuan error."""
        has_error = any(
            finding.severity == "error"
            for finding in (*self.deterministic_findings, *self.evaluator_findings)
        )
        if self.passed and has_error:
            raise ValueError("a passing quality result cannot contain an error finding")
        if not self.passed and not has_error:
            raise ValueError("a failed quality result requires an error finding")
        return self
