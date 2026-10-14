"""Memvalidasi kontrak keputusan dan metrik tanpa menebak actor historis."""

from datetime import date

import pytest
from pydantic import ValidationError

from contracts.api.v1.dashboard import ArxivCategoryCount, ResearchMetrics
from contracts.api.v1.papers import DailyList


def test_legacy_daily_list_is_read_only_without_explicit_deadline():
    """Daftar lama tetap terbaca tanpa memberi izin memilih secara implisit."""
    daily = DailyList(id="list", local_date=date(2026, 10, 13), status="ACTIVE", items=[])
    assert daily.can_select is False
    assert daily.finalized_by is None


@pytest.mark.parametrize("field", ResearchMetrics.model_fields)
def test_research_metrics_reject_negative_counts(field):
    """Seluruh metrik menolak jumlah negatif pada batas kontrak API."""
    with pytest.raises(ValidationError):
        ResearchMetrics(**{field: -1})


def test_category_count_rejects_negative_total():
    """Kategori tidak dapat mengiklankan nilai negatif sebagai jumlah paper baru."""
    with pytest.raises(ValidationError):
        ArxivCategoryCount(category_code="cs.AI", count=-1)
