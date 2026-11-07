"""Skema dokumen laporan bersama untuk format bawaan maupun format pengguna."""

from typing import Annotated, Literal
from pydantic import Field, model_validator
from contracts.format_studio import StudioModel, SourceEvidence


class ParagraphBlock(StudioModel):
    """Menyimpan satu paragraf beserta relasi poin dan bukti sumbernya."""

    type: Literal["paragraph"] = "paragraph"
    text: str = Field(min_length=1, max_length=30000)
    point_id: str | None = None
    addresses: list[str] = Field(default_factory=list)
    evidence: list[SourceEvidence] = Field(default_factory=list)


class TableBlock(StudioModel):
    """Mempertahankan sel dan caption tabel tanpa HTML yang dibuat model."""

    type: Literal["table"] = "table"
    source_visual_id: str | None = None
    caption: str = Field(default="", max_length=5000)
    rows: list[list[str]] = Field(min_length=1, max_length=500)


class FigureBlock(StudioModel):
    """Menunjuk hanya endpoint gambar terkontrol dan bukan URL eksternal."""

    type: Literal["figure"] = "figure"
    source_visual_id: str | None = None
    caption: str = Field(default="", max_length=5000)
    asset_path: str = Field(pattern=r"^/(?:assets/[0-9a-f]{64}/[0-9a-f]{64}|v1/[A-Za-z0-9/_-]+)$")


ContentBlock = Annotated[ParagraphBlock | TableBlock | FigureBlock, Field(discriminator="type")]


class DocumentSection(StudioModel):
    """Menjadikan judul dan susunan bagian sebagai data format yang dinamis."""

    id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    blocks: list[ContentBlock] = Field(min_length=1, max_length=500)


class ReportDocument(StudioModel):
    """Menjadi kontrak tunggal isi laporan tanpa tabel atau kelas per format baru."""

    schema_version: Literal["report-document@1.0"] = "report-document@1.0"
    title: str = Field(min_length=1, max_length=1000)
    format_key: str = Field(min_length=1, max_length=100)
    format_revision: int = Field(default=1, ge=1)
    language: str = Field(default="Indonesian", max_length=40)
    source_identifier: str = Field(min_length=1, max_length=100)
    source_hash: str | None = None
    sections: list[DocumentSection] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_sections(self):
        """Mencegah bagian beridentitas sama menimpa isi pada pembaca dinamis."""
        if len({section.id for section in self.sections}) != len(self.sections):
            raise ValueError("Document section IDs must be unique")
        return self
