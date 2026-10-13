"""Skema kontrak permintaan dan hasil generate daftar harian."""

from typing import List, Optional
from pydantic import BaseModel, Field


class DailyListGenerateRequest(BaseModel):
    """Permintaan pembuatan laporan untuk daftar paper harian."""
    paper_ids: List[str] = Field(min_length=1, max_length=10)
    pipeline_version: Optional[str] = None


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
