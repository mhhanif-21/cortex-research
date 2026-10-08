"""Hierarki error terminal untuk pipeline format laporan produksi."""

from __future__ import annotations


class ReportFormatError(RuntimeError):
    """Error dasar hasil terminal pada pipeline format laporan."""


class SchemaValidationError(ReportFormatError):
    """Error ketika keluaran model tidak memenuhi kontrak lokal."""


__all__ = [
    "ReportFormatError",
    "SchemaValidationError",
]
