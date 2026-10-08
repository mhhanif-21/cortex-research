"""Kontrak pencarian paper kustom dan pembuatan laporan dari kandidat terpilih."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from .base import ApiContractModel, CONTRACT_VERSION
from .report_pipeline import PipelineVersion


class CustomSearchRequest(ApiContractModel):
    """Permintaan pencarian paper sesuai satu kategori arXiv."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    category_key: str = Field(min_length=1, max_length=64)
    max_results: int = Field(ge=1, le=10, default=10)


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
    candidates: list[CustomSearchCandidate]
    total_found: int
    total_excluded: int
    total_no_html: int


class CustomSearchGenerateRequest(ApiContractModel):
    """Pengguna memilih ID kandidat untuk pembuatan laporan."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    selected_candidate_ids: list[UUID] = Field(min_length=1, max_length=10)
    pipeline_version: PipelineVersion | None = None


class CustomSearchGenerateResponse(ApiContractModel):
    """Hasil pembuatan laporan dari kandidat pencarian kustom terpilih."""

    generated_count: int
    skipped_count: int
    generated_papers: list[dict]
