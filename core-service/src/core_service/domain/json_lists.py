"""Helper kanonik koersi nilai JSON/array menjadi daftar string bersih."""

from __future__ import annotations

import json


def string_list(value: object, *, single_value_fallback: bool = False) -> list[str]:
    """Mengubah nilai JSON/array menjadi daftar string tanpa entri kosong.

    ``single_value_fallback`` mempertahankan perilaku kolom teks lama yang tidak
    dapat di-parse sebagai JSON dengan memperlakukannya sebagai satu nilai.
    """

    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            if single_value_fallback and value.strip():
                return [value.strip()]
            return []
    if not isinstance(value, (list, tuple)):
        return []
    items = [str(item).strip() for item in value if str(item).strip()]
    if len(items) > 3 and items[0] == "[" and ('"' in items or "'" in items):
        try:
            parsed = json.loads("".join(items))
        except ValueError:
            parsed = None
        if isinstance(parsed, (list, tuple)):
            return [str(item).strip() for item in parsed if str(item).strip()]
    return items


__all__ = ["string_list"]
