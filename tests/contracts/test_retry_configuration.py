"""Pengujian konfigurasi batas retry bersama pada API dan worker."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core-service" / "src"))
sys.path.insert(0, str(ROOT / "compute-worker" / "src"))

from compute_worker.repository.job_retry_policy import (  # noqa: E402
    get_max_attempts_per_day as get_worker_max_attempts_per_day,
)
from contracts.retry_configuration import (  # noqa: E402
    DEFAULT_MAX_ATTEMPTS_PER_DAY,
    get_max_attempts_per_day,
)
from core_service.domain.report_pipeline_base import (  # noqa: E402
    get_max_attempts_per_day as get_api_max_attempts_per_day,
)


@pytest.mark.parametrize(
    "raw_value, expected",
    [
        (None, DEFAULT_MAX_ATTEMPTS_PER_DAY),
        ("", DEFAULT_MAX_ATTEMPTS_PER_DAY),
        ("   ", DEFAULT_MAX_ATTEMPTS_PER_DAY),
        ("invalid", DEFAULT_MAX_ATTEMPTS_PER_DAY),
        ("0", DEFAULT_MAX_ATTEMPTS_PER_DAY),
        ("-2", DEFAULT_MAX_ATTEMPTS_PER_DAY),
        (" 7 ", 7),
    ],
)
def test_retry_cap_configuration_is_shared_by_api_and_worker(
    monkeypatch: pytest.MonkeyPatch, raw_value: str | None, expected: int
) -> None:
    """Memastikan nilai kosong, tidak valid, dan positif konsisten di semua pemanggil."""

    if raw_value is None:
        monkeypatch.delenv("REPORT_MAX_ATTEMPTS_PER_DAY", raising=False)
    else:
        monkeypatch.setenv("REPORT_MAX_ATTEMPTS_PER_DAY", raw_value)

    assert get_max_attempts_per_day() == expected
    assert get_api_max_attempts_per_day() == expected
    assert get_worker_max_attempts_per_day() == expected
