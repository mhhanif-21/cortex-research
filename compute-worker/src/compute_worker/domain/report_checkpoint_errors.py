"""Exception domain untuk kegagalan validasi checkpoint report."""

from __future__ import annotations


class CheckpointCorruptError(Exception):
    """Dilempar saat hash checkpoint tidak cocok dengan payload yang dimuat."""


class CheckpointMissingError(Exception):
    """Kegagalan pointer checkpoint hilang yang harus ditolak agar side effect run lama tidak diulang."""


class CheckpointVersionMismatchError(Exception):
    """Dilempar saat versi schema checkpoint tidak kompatibel."""
