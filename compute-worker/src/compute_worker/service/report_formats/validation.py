"""Validator primitif bersama untuk keluaran JSON model empat format laporan.

Setiap format memakai pesan error yang identik sehingga perilaku validasi tetap
konsisten tanpa menduplikasi helper di masing-masing modul format.
"""

from __future__ import annotations

from typing import Any, Mapping

from compute_worker.service.report_formats.errors import SchemaValidationError


def require_mapping(payload: Any, label: str) -> Mapping[str, Any]:
    """Memastikan payload adalah object JSON sebelum field-nya dibaca."""

    if not isinstance(payload, Mapping):
        raise SchemaValidationError(f"{label} harus berupa object JSON")
    return payload


def require_text(value: Any, label: str) -> str:
    """Memastikan nilai adalah string tidak kosong dan menormalkan spasinya."""

    if not isinstance(value, str) or not value.strip():
        raise SchemaValidationError(f"{label} harus string tidak kosong")
    return " ".join(value.split())


__all__ = [
    "require_mapping",
    "require_text",
]
