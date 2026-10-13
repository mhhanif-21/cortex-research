"""Pembacaan konfigurasi runtime worker dari environment."""

from __future__ import annotations

import os


def read_positive_int(name: str, default: int) -> int:
    """Membaca integer positif dari environment dengan validasi fail-closed."""

    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value
