"""Kontrak spesifikasi format, keputusan percakapan dan laporan percobaan Studio."""

from __future__ import annotations

from typing import Annotated, Literal
from math import floor
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_serializer, model_validator

SectionId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")]


class StudioModel(BaseModel):
    """Menolak field asing pada JSON provider serta memvalidasi batas domain."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SectionRule(StudioModel):
    """Mendeskripsikan isi, catatan pengguna, ukuran dan dependensi satu bagian format."""

    id: SectionId
    title: str = Field(min_length=1, max_length=120)
    # Nama description diterima sebagai alias agar data lama dan hash revisi tersimpan tidak berubah.
    instructions: str = Field(min_length=1, max_length=3000, validation_alias=AliasChoices("instructions", "description"),
                              description="Content description: what this section must explain and contain.")
    user_notes: str = Field(default="", max_length=2000,
                            description="Section-specific notes from the user such as emphasis, style or paragraph preferences.")
    required_topics: list[str] = Field(default_factory=list, max_length=15)
    min_words: int = Field(ge=0, le=1500)
    max_words: int = Field(ge=20, le=2000)
    depends_on: list[str] = Field(default_factory=list, max_length=12)
    coverage_from: list[str] = Field(default_factory=list, max_length=12)
    figures: Literal["auto", "never", "required", "ask"] = "auto"
    tables: Literal["auto", "never", "required", "ask"] = "auto"

    @model_serializer(mode="wrap")
    def omit_empty_notes(self, handler):
        """Menghilangkan catatan kosong agar hash spesifikasi lama tetap identik setelah dibaca ulang."""
        data = handler(self)
        if not data.get("user_notes"):
            data.pop("user_notes", None)
        return data

    @model_validator(mode="after")
    def valid_length(self) -> "SectionRule":
        """Memastikan batas panjang setiap bagian dapat dipenuhi."""
        if self.min_words > self.max_words:
            raise ValueError("section length range is contradictory")
        return self


class LengthRule(StudioModel):
    """Mengikat perbandingan panjang dua bagian pada identitas bagian tetap."""

    longer_section: str
    shorter_section: str
    minimum_ratio: float = Field(ge=1.0, le=10.0)


class FormatSpecification(StudioModel):
    """Menyimpan aturan reusable tanpa menyertakan fakta khusus paper contoh."""

    name: str = Field(min_length=1, max_length=100)
    language: str = Field(default="Indonesian", min_length=2, max_length=40)
    # Nama overview diterima sebagai alias dari instructions untuk kompatibilitas data tersimpan.
    instructions: str = Field(min_length=1, max_length=5000, validation_alias=AliasChoices("instructions", "overview"),
                              description="Overview: purpose and general style of the whole report format.")
    sections: list[SectionRule] = Field(min_length=1, max_length=12)
    length_rules: list[LengthRule] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def valid_references(self) -> "FormatSpecification":
        """Menolak ID ganda, referensi asing dan dependensi yang tidak berurutan."""
        identifiers = [section.id for section in self.sections]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("section identifiers must be unique")
        seen: set[str] = set()
        for section in self.sections:
            if not set(section.depends_on).issubset(seen):
                raise ValueError("dependencies must refer to earlier sections")
            if not set(section.coverage_from).issubset(set(section.depends_on)):
                raise ValueError("coverage requirements must refer to declared dependencies")
            seen.add(section.id)
        for rule in self.length_rules:
            if rule.longer_section not in seen or rule.shorter_section not in seen:
                raise ValueError("length rule references an unknown section")
            if rule.longer_section == rule.shorter_section:
                raise ValueError("length rule must compare different sections")
            if identifiers.index(rule.shorter_section) > identifiers.index(rule.longer_section):
                raise ValueError("length rules must refer to an earlier shorter section")
            by_id = {section.id: section for section in self.sections}
            if by_id[rule.shorter_section].min_words * rule.minimum_ratio > by_id[rule.longer_section].max_words:
                raise ValueError("length ratio cannot fit the section word ranges")
        self.word_limits()
        return self

    def word_limits(self) -> dict[str, int]:
        """Membatasi bagian awal agar seluruh rasio berikutnya tetap dapat dipenuhi tanpa mengubah definisi."""
        limits = {section.id: section.max_words for section in self.sections}
        for section in reversed(self.sections):
            for rule in self.length_rules:
                if rule.shorter_section == section.id:
                    limits[section.id] = min(limits[section.id], floor(limits[rule.longer_section] / rule.minimum_ratio))
            if limits[section.id] < max(1, section.min_words):
                raise ValueError("combined length ratios cannot fit the section word ranges")
        return limits


class ExampleFeedback(StudioModel):
    """Memisahkan koreksi satu contoh dari definisi format reusable."""

    paper_id: str = Field(min_length=1, max_length=100)
    instructions: str = Field(min_length=1, max_length=6000)


class DialogueDecision(StudioModel):
    """Membedakan revisi, percobaan dan persetujuan tanpa efek samping model langsung."""

    intent: Literal["discuss", "revise", "preview", "summarize", "publish"]
    reply: str = Field(min_length=1, max_length=6000)
    specification: FormatSpecification | None = None
    paper_ids: list[str] = Field(default_factory=list, max_length=3)
    clarification_required: bool = False
    preview_requested: bool = False
    example_feedback: list[ExampleFeedback] = Field(max_length=3)
    target_section_ids: list[SectionId] = Field(default_factory=list, max_length=12,
        description="Only for preview or revise: section IDs of the latest example to regenerate; empty means the whole report.")
    updated_conversation_summary: str | None = Field(default=None, max_length=1500,
        description="Compact rewrite of long-term conversation memory; null when nothing needs updating.")

    @model_validator(mode="after")
    def valid_targets(self) -> "DialogueDecision":
        """Menolak target bagian ganda atau target yang dipasangkan dengan intent tanpa generasi contoh."""
        if len(set(self.target_section_ids)) != len(self.target_section_ids):
            raise ValueError("target section identifiers must be unique")
        if self.target_section_ids and self.intent not in {"preview", "revise"}:
            raise ValueError("target sections are only valid for preview or revise intents")
        return self


class SourceEvidence(StudioModel):
    """Memilih ID bukti; kutipan dan lokasi diisi ulang dari katalog sumber backend."""

    evidence_id: str = Field(min_length=1, max_length=100)
    source_section_id: str | None = None
    quote: str | None = None


class SectionPlan(StudioModel):
    """Menghubungkan satu bagian format dengan pokok isi dan bukti paper."""

    section_id: str
    key_points: list[str] = Field(min_length=1, max_length=15,
                                description="Distinct concrete source-backed facts and causal relationships for report paragraphs; not generic required-topic labels or format headings.")
    evidence: list[SourceEvidence] = Field(min_length=1, max_length=12)
    visual_ids: list[str] = Field(default_factory=list, max_length=4)
    visual_reason: str = Field(max_length=3000)


class StudioPlan(StudioModel):
    """Menyusun rencana isi dan kebutuhan klarifikasi visual dari sumber nyata."""

    sections: list[SectionPlan] = Field(min_length=1, max_length=12)
    clarification_question: str | None = None


class ContentPoint(StudioModel):
    """Mengikat satu pokok uraian dengan poin sebelumnya dan bukti sumber."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,59}$")
    text: str = Field(min_length=1, max_length=12000,
                      description="A developed narrative paragraph with multiple complete sentences explaining mechanism, rationale or qualifications; never a short bullet outline.")
    addresses: list[str] = Field(default_factory=list, max_length=60)
    evidence: list[SourceEvidence] = Field(min_length=1, max_length=8)


class SectionOutput(StudioModel):
    """Menghasilkan isi bagian tanpa HTML atau URL visual buatan model."""

    section_id: str
    points: list[ContentPoint] = Field(min_length=1, max_length=60)
    visual_ids: list[str] = Field(default_factory=list, max_length=4)
    visual_explanation: str = Field(max_length=3000)


class StudioBatchWriteOutput(StudioModel):
    """Menampung satu sampai tiga bagian berurutan yang ditulis dalam satu panggilan model."""

    sections: list[SectionOutput] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def unique_sections_and_visuals(self) -> "StudioBatchWriteOutput":
        """Mencegah bagian ganda dan satu visual dipakai oleh dua bagian dalam batch yang sama."""
        identifiers = [section.section_id for section in self.sections]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("batch section identifiers must be unique")
        visuals = [identifier for section in self.sections for identifier in section.visual_ids]
        if len(set(visuals)) != len(visuals):
            raise ValueError("a visual may be used by only one section in a batch")
        return self


class ReviewFinding(StudioModel):
    """Menjelaskan kesalahan isi yang harus diperbaiki pada bagian tertentu."""

    section_id: str
    issue: str = Field(min_length=1, max_length=2000)


class StudioReview(StudioModel):
    """Mengembalikan hasil pemeriksaan makna yang tetap membutuhkan penilaian manusia."""

    findings: list[ReviewFinding] = Field(default_factory=list, max_length=2048)
    assessment: str = Field(min_length=1, max_length=4000)


class ParagraphSupport(StudioModel):
    """Memeriksa dukungan sumber untuk satu paragraf tanpa memercayai relasi yang dinyatakan writer."""

    point_id: str
    supported: bool
    distinct: bool
    repeats_point_ids: list[str] = Field(max_length=60)
    evidence_ids: list[str] = Field(max_length=15,
                                  description="Copy exact evidence_id values from the supplied original source catalog, including any visual: prefix. Never use section IDs or invent evidence IDs.")
    issue: str = Field(max_length=1200)


class TopicCoverage(StudioModel):
    """Memeriksa secara eksplisit setiap pokok isi yang diwajibkan format."""

    topic: str
    covered: bool
    issue: str = Field(max_length=1200)


class ProblemCoverage(StudioModel):
    """Mengikat penilaian jawaban masalah pada kutipan nyata dari teks hasil."""

    point_id: str
    covered: bool
    source_supported: bool
    response_point_ids: list[str] = Field(max_length=60,
                                        description="Copy exact point_id values from report paragraphs that substantively answer this problem. Never invent or paraphrase report text.")
    issue: str = Field(max_length=1200)


class SectionSemanticReview(StudioModel):
    """Memisahkan pemeriksaan paragraf, topik dan sebab-akibat untuk satu bagian laporan."""

    section_id: str
    paragraph_checks: list[ParagraphSupport] = Field(max_length=61)
    topic_checks: list[TopicCoverage] = Field(max_length=15)
    coverage_checks: list[ProblemCoverage] = Field(max_length=60)
    findings: list[ReviewFinding] = Field(default_factory=list, max_length=20)
    assessment: str = Field(min_length=1, max_length=2000)


STUDIO_OUTPUT_MODELS = {
    "format-studio-dialogue@1.0": DialogueDecision,
    "format-studio-plan@1.0": StudioPlan,
    "format-studio-section@1.0": SectionOutput,
    "format-studio-batch-write@1.0": StudioBatchWriteOutput,
    "format-studio-review@1.0": StudioReview,
    "format-studio-section-review@3.0": SectionSemanticReview,
}
