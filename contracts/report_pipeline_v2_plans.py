"""Kontrak rencana konten dan struktur untuk pipeline laporan v2."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from .report_pipeline_v2_base import (
    _require_non_blank,
    _require_non_blank_references,
    _validate_reference_values,
)
from .validation import ContractBaseModel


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
        """Menolak identitas berulang pada rencana konten laporan."""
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
        """Menolak konten hasil generasi pada struktur kontainer rencana laporan."""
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
        """Memvalidasi keunikan identitas bagian dan visual pada rencana struktur."""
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
