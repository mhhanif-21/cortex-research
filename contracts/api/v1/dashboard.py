"""Kontrak ringkasan status paper sepanjang waktu untuk dashboard pengguna."""

from datetime import date, datetime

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


class ArxivDailyCount(ApiContractModel):
    """Nilai arXiv harian terakhir beserta tanggal lokal dan waktu pembaruannya."""

    local_date: date
    count: int = Field(ge=0)
    updated_at: datetime
    timezone: str
    active: bool


class DashboardSummary(ApiContractModel):
    """Ringkasan paper pengguna tanpa pembatasan tanggal atau penggandaan laporan."""

    total: int = Field(ge=0)
    status_counts: DashboardStatusCounts
    arxiv_today: ArxivDailyCount | None = None
