"""Kontrak pencarian paper kustom dan pembuatan laporan dari kandidat terpilih."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .base import ApiContractModel, CONTRACT_VERSION
from .report_pipeline import BuiltinPipelineVersion, validate_format_choice


class CustomSearchRequest(ApiContractModel):
    """Permintaan pencarian untuk satu atau lebih kategori arxiv dipisah koma."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    category_key: str | None = Field(default=None, min_length=1, max_length=512)
    max_results: int = Field(ge=1, le=10, default=10)

    @model_validator(mode="after")
    def require_category(self) -> "CustomSearchRequest":
        """Memvalidasi category_key wajib terisi dan tidak memiliki segmen kosong."""
        if self.category_key is None or not self.category_key.strip():
            raise ValueError("category_key is required")
        segments = [part.strip() for part in self.category_key.split(",")]
        if any(not segment for segment in segments):
            raise ValueError("category_key must not contain empty segments")
        return self

    def resolved_category_keys(self) -> list[str]:
        """Mengurai kategori menjadi daftar key unik dengan urutan asli."""
        keys = [part.strip() for part in (self.category_key or "").split(",") if part.strip()]
        return list(dict.fromkeys(keys))


class CustomSearchCategory(ApiContractModel):
    """Satu kategori terpilih beserta nama tampilannya pada satu sesi pencarian."""

    category_key: str
    category_name: str


class CustomSearchCandidate(ApiContractModel):
    """Satu kandidat paper yang dikembalikan dari pencarian kustom."""

    candidate_id: UUID
    arxiv_id: str
    revision: str
    title: str
    authors: list[str]
    abstract_en: str
    abstract_id: str | None = None
    published_at: datetime
    source_url: str
    search_rank: int


class CustomSearchResponse(ApiContractModel):
    """Hasil pencarian kustom dengan kandidat yang lolos filter dan punya HTML."""

    session_id: UUID
    category_key: str
    category_name: str
    categories: list[CustomSearchCategory] = Field(default_factory=list)
    candidates: list[CustomSearchCandidate]
    total_found: int
    total_excluded: int
    total_no_html: int


class CustomSearchGenerateRequest(ApiContractModel):
    """Pengguna memilih ID kandidat untuk pembuatan laporan."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    selected_candidate_ids: list[UUID] = Field(min_length=1, max_length=10)
    pipeline_version: BuiltinPipelineVersion | None = None
    format_id: UUID | None = None
    format_revision: int | None = Field(default=None, ge=1)
    valid_format_reference = model_validator(mode="after")(validate_format_choice)



class CustomSearchGenerateResponse(ApiContractModel):
    """Hasil pembuatan laporan dari kandidat pencarian kustom terpilih."""

    generated_count: int
    skipped_count: int
    generated_papers: list[dict]
