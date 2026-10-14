"""Konfigurasi retry harian bersama untuk API dan worker."""

from __future__ import annotations

import os

DEFAULT_MAX_ATTEMPTS_PER_DAY = 3


def get_max_attempts_per_day() -> int:
    """Mengambil batas retry harian positif atau memakai nilai baku bersama."""

    raw = os.getenv("REPORT_MAX_ATTEMPTS_PER_DAY")
    if raw is not None and raw.strip():
        try:
            value = int(raw.strip())
            if value > 0:
                return value
        except ValueError:
            pass
    return DEFAULT_MAX_ATTEMPTS_PER_DAY
