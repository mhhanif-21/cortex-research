"""Kontrak badan bagian untuk tahap penulis laporan v2."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from .report_pipeline_v2_base import (
    _require_non_blank,
    _require_non_blank_references,
    _validate_body_text,
)
from .validation import ContractBaseModel


class VisualLead(ContractBaseModel):
    """Indonesian explanatory lead for one approved visual."""

    visual_id: str = Field(min_length=1)
    lead_indonesian: str = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1)

    _validate_text = field_validator("visual_id", "lead_indonesian")(_require_non_blank)
    _validate_evidence = field_validator("evidence_refs")(_require_non_blank_references)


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
        """Menolak identitas visual utama yang berulang pada satu bagian laporan."""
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
        """Memastikan identitas setiap bagian laporan bersifat unik."""
        section_ids = [body.source_section_id for body in self.section_bodies]
        if len(section_ids) != len(set(section_ids)):
            raise ValueError("section_bodies must use unique source_section_id values")
        return self
