"""Kontrak ringkasan status paper sepanjang waktu untuk dashboard pengguna."""

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from .base import ApiContractModel


class DashboardStatusCounts(ApiContractModel):
    """Hitungan status tampilan; laporan siap termasuk accepted dan gagal termasuk failed."""

    discovered: int = Field(default=0, ge=0)
    offered: int = Field(default=0, ge=0)
    pending_triage: int = Field(default=0, ge=0)
    accepted: int = Field(default=0, ge=0)
    rejected: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    deferred: int = Field(default=0, ge=0)
    processing: int = Field(default=0, ge=0)


class ResearchMetrics(ApiContractModel):
    """Menghitung paper unik menurut laporan berhasil dan keputusan eksplisit."""

    total_processed: int = Field(default=0, ge=0)
    reports_generated: int = Field(default=0, ge=0)
    rejected_by_user: int = Field(default=0, ge=0)
    selected_by_llm: int = Field(default=0, ge=0)
    skipped_by_llm: int = Field(default=0, ge=0)


class ArxivCategoryCount(ApiContractModel):
    """Jumlah pengumuman baru untuk satu kategori arXiv aktif."""

    category_code: str
    name: str | None = None
    count: int = Field(ge=0)


class ArxivDailyCount(ApiContractModel):
    """Nilai arXiv harian terakhir beserta tanggal lokal dan waktu pembaruannya."""

    local_date: date
    count: int = Field(ge=0)
    updated_at: datetime
    timezone: str
    active: bool
    announcement_date: date | None = None
    source_timezone: str = "America/New_York"
    total_unique: int | None = Field(default=None, ge=0)
    categories: list[ArxivCategoryCount] = Field(default_factory=list)
    data_status: Literal["fresh", "stale", "unavailable", "no_announcement"] = "unavailable"
    last_success_at: datetime | None = None


class ArxivMainCategoryCount(ApiContractModel):
    """Menghitung paper unik untuk satu domain utama katalog kanonik."""

    key: str
    name: str
    count: int = Field(ge=0)


class ArxivGlobalSummary(ApiContractModel):
    """Snapshot delapan domain publik dengan tanggal batch dan status kesegaran."""

    announcement_date: date
    total_unique: int = Field(ge=0)
    updated_at: datetime
    source_timezone: str = "America/New_York"
    data_status: Literal["fresh", "stale", "no_announcement"]
    categories: list[ArxivMainCategoryCount] = Field(min_length=8, max_length=8)


class DashboardSummary(ApiContractModel):
    """Ringkasan paper pengguna tanpa pembatasan tanggal atau penggandaan laporan."""

    total: int = Field(ge=0)
    status_counts: DashboardStatusCounts
    arxiv_today: ArxivDailyCount | None = None
    arxiv_global: ArxivGlobalSummary | None = None
    research_metrics: ResearchMetrics = Field(default_factory=ResearchMetrics)
