"""Skema kontrak permintaan dan hasil generate daftar harian."""

from typing import List, Optional
from pydantic import BaseModel, Field, model_validator
from uuid import UUID
from .report_pipeline import BuiltinPipelineVersion, validate_format_choice


class DailyListGenerateRequest(BaseModel):
    """Permintaan pembuatan laporan untuk daftar paper harian."""
    paper_ids: List[str] = Field(min_length=1, max_length=10)
    pipeline_version: BuiltinPipelineVersion | None = None
    format_id: UUID | None = None
    format_revision: int | None = Field(default=None, ge=1)
    valid_format_reference = model_validator(mode="after")(validate_format_choice)


class DailyListGeneratedPaper(BaseModel):
    """Ringkasan paper yang laporannya berhasil dibuat pada daftar harian."""
    paper_id: str
    job_id: str
    title: str


class DailyListGenerateResponse(BaseModel):
    """Respons pembuatan laporan daftar harian beserta ringkasan hasilnya."""
    generated_count: int
    skipped_count: int
    generated_papers: List[DailyListGeneratedPaper] = Field(default_factory=list)
