"""Definisi prompt terpercaya untuk pipeline laporan HTML v2 yang terisolasi."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Mapping

from contracts.report_pipeline_v2 import PipelineStage


HTML_PIPELINE_PROMPT_VERSION = "v2.0"


@dataclass(frozen=True)
class HtmlPipelinePrompt:
    """One trusted instruction bundle; untrusted paper data stays outside it."""

    stage: PipelineStage
    prompt_id: str
    system_instruction: str
    output_schema_id: str

    @property
    def prompt_hash(self) -> str:
        """Menghitung hash kanonik prompt berdasarkan tahap, id, dan versinya."""
        canonical = json.dumps(
            {
                "stage": self.stage,
                "prompt_id": self.prompt_id,
                "prompt_version": HTML_PIPELINE_PROMPT_VERSION,
                "system_instruction": self.system_instruction,
                "output_schema_id": self.output_schema_id,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return f"sha256:{hashlib.sha256(canonical).hexdigest()}"

    def safe_metadata(self) -> dict[str, str]:
        """Menyusun metadata prompt yang aman untuk dilampirkan pada jejak lineage."""
        return {
            "prompt_id": self.prompt_id,
            "prompt_version": HTML_PIPELINE_PROMPT_VERSION,
            "prompt_hash": self.prompt_hash,
            "output_schema_id": self.output_schema_id,
        }


_PROMPTS: tuple[HtmlPipelinePrompt, ...] = (
    HtmlPipelinePrompt(
        stage="1a_content_plan",
        prompt_id="html-content-plan",
        output_schema_id="research-content-plan@2.0",
        system_instruction=(
            "Analyze one normalized paper only. Select concise source-grounded findings and source-manifest visuals. "
            "Select the smallest set of visuals that materially helps a reader understand the method or main results. "
            "All narrative fields must be in Bahasa Indonesia. Return JSON for the contract only. Do not compare papers, search, create headings, Markdown, or chain-of-thought."
        ),
    ),
    HtmlPipelinePrompt(
        stage="1b_structure_plan",
        prompt_id="html-structure-plan",
        output_schema_id="research-structure-plan@2.0",
        system_instruction=(
            "Plan placement for every reportable source section in source order. Preserve exact English headings, "
            "levels, and section kinds. For content_section, key_point_ids must contain finding_id values from content_plan. "
            "For container_only, key_point_ids and visual_placements must be empty. Provide purpose and key_point in Bahasa Indonesia. "
            "Place every visual selected by Plan 1 exactly once in its most relevant section with a clear placement_intent and needs_interpretation flag. "
            "Return JSON only; do not merge, rename, compare, or add sections."
        ),
    ),
    HtmlPipelinePrompt(
        stage="3_write",
        prompt_id="html-section-bodies",
        output_schema_id="report-section-bodies@2.0",
        system_instruction=(
            "Write Indonesian prose bodies and Indonesian visual leads only for the planned sections. "
            "Never return a title, heading, Markdown document syntax, HTML, visual marker, or chain-of-thought. "
            "BAHASA WAJIB: semua prose dan visual_leads harus Bahasa Indonesia, kecuali istilah teknis, nama model, singkatan, dan variabel. "
            "DILARANG mengosongkan prose atau hanya mengembalikan template/placeholder generik. Tuliskan analisis ilmiah yang komprehensif, kaya fakta, dan mendalam untuk setiap bagian konten berdasarkan temuan paper. "
            "Pertahankan rumus matematika penting dari paper sumber menggunakan notasi LaTeX inline \\(...\\). "
            "Untuk setiap visual yang direncanakan, tuliskan tepat satu visual_lead berupa kalimat pengantar dalam Bahasa Indonesia yang menjelaskan peran visual tersebut."
        ),
    ),
    HtmlPipelinePrompt(
        stage="4_evaluate",
        prompt_id="html-quality-evaluation",
        output_schema_id="research-report-quality@2.0",
        system_instruction=(
            "Evaluate the supplied canonical report against its source mapping. Return concise structured findings only. "
            "Do not rewrite content, reveal chain-of-thought, or override deterministic validation."
        ),
    ),
    HtmlPipelinePrompt(
        stage="4b_repair",
        prompt_id="html-section-repair",
        output_schema_id="report-section-bodies@2.0",
        system_instruction=(
            "Repair only the listed section bodies using safe findings. Return the complete section-bodies JSON contract. "
            "Do not emit headings, Markdown, HTML, visual markers, or chain-of-thought."
        ),
    ),
    HtmlPipelinePrompt(
        stage="5_signal",
        prompt_id="html-compressed-signal",
        output_schema_id="research-compressed-signal@2.0",
        system_instruction=(
            "Produce a concise source-grounded signal after final quality validation. Return JSON only and no chain-of-thought."
        ),
    ),
)


class HtmlPipelinePromptRegistry:
    """Expose v2 prompts without changing the legacy prompt registry."""

    def __init__(self, prompts: tuple[HtmlPipelinePrompt, ...] = _PROMPTS) -> None:
        """Mengikat prompts untuk operasi HtmlPipelinePromptRegistry."""
        self._by_stage = {prompt.stage: prompt for prompt in prompts}
        if set(self._by_stage) != {prompt.stage for prompt in _PROMPTS}:
            raise ValueError("HTML pipeline prompt registry is incomplete")

    def get(self, stage: PipelineStage) -> HtmlPipelinePrompt:
        """Mengambil definisi prompt berdasarkan tahap pipeline, gagal bila tidak dikenal."""
        try:
            return self._by_stage[stage]
        except KeyError as exc:
            raise ValueError(f"unknown HTML pipeline stage: {stage}") from exc

    def build_request(
        self,
        *,
        stage: PipelineStage,
        untrusted_input: Mapping[str, object],
    ) -> dict[str, object]:
        """Membangun payload permintaan LLM untuk tahap pipeline HTML tertentu."""
        prompt = self.get(stage)
        return {
            "stage": stage,
            "pipeline_version": "html_single_paper_v2",
            "trusted_prompt": {
                "system_instruction": prompt.system_instruction,
                **prompt.safe_metadata(),
            },
            "untrusted_input": dict(untrusted_input),
        }


__all__ = [
    "HTML_PIPELINE_PROMPT_VERSION",
    "HtmlPipelinePrompt",
    "HtmlPipelinePromptRegistry",
]
