"""Validasi kontrak dashboard dan penghitung arXiv sebelum dipakai oleh klien."""

from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from contracts.api.v1.dashboard import ArxivDailyCount, DashboardStatusCounts, DashboardSummary


def test_dashboard_empty_counts_and_unavailable_counter() -> None:
    """Memastikan status kosong bernilai nol dan penghitung belum tersedia bernilai null."""
    summary = DashboardSummary(total=0, status_counts=DashboardStatusCounts())
    assert all(value == 0 for value in summary.status_counts.model_dump().values())
    assert summary.model_dump(mode="json")["arxiv_today"] is None


@pytest.mark.parametrize("field", DashboardStatusCounts.model_fields)
def test_dashboard_rejects_negative_status_counts(field: str) -> None:
    """Menolak setiap hitungan negatif pada kontrak ringkasan status."""
    with pytest.raises(ValidationError):
        DashboardStatusCounts(**{field: -1})


def test_arxiv_zero_count_retains_refresh_metadata() -> None:
    """Memastikan nol yang sah tetap membawa tanggal lokal dan waktu pembaruan."""
    counter = ArxivDailyCount(
        local_date=date(2026, 10, 12), count=0,
        updated_at=datetime(2026, 10, 12, tzinfo=timezone.utc),
        timezone="Asia/Jakarta", active=True,
    )
    payload = counter.model_dump(mode="json")
    assert payload["count"] == 0
    assert payload["local_date"] == "2026-10-12"
    assert payload["updated_at"].endswith("Z")


def test_dashboard_rejects_negative_total() -> None:
    """Menolak jumlah paper total negatif meskipun seluruh status kosong."""
    with pytest.raises(ValidationError):
        DashboardSummary(total=-1, status_counts=DashboardStatusCounts())


def test_processed_metric_rejects_negative_count() -> None:
    """Menolak nilai processed negatif tanpa mengubah arti total seluruh paper."""
    from contracts.api.v1.dashboard import ResearchMetrics
    with pytest.raises(ValidationError):
        ResearchMetrics(total_processed=-1)
