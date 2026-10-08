"""Pembangun skema JSON respons model dalam dialek Gemini."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def schema_object(properties: dict[str, Any], required: Sequence[str]) -> dict[str, Any]:
    """Membentuk skema objek Gemini dengan properti dan field wajib tertentu."""

    return {"type": "OBJECT", "properties": properties, "required": list(required)}


def schema_array(item: dict[str, Any]) -> dict[str, Any]:
    """Membentuk skema larik Gemini dengan skema elemen tertentu."""

    return {"type": "ARRAY", "items": item}


__all__ = [
    "schema_array",
    "schema_object",
]
