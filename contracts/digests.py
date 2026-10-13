"""Helper digest SHA-256 kanonik yang dipakai core-service dan compute-worker."""

from __future__ import annotations

import hashlib
import json


def sha256_text(value: str) -> str:
    """Menghitung digest sha256 berprefix kanonik untuk teks utf-8."""

    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_bytes(value: bytes) -> str:
    """Menghitung digest sha256 berprefix kanonik untuk payload byte."""

    return "sha256:" + hashlib.sha256(value).hexdigest()


def sha256_json(value: object) -> str:
    """Menghitung digest sha256 dari JSON kanonik tanpa escape ascii."""

    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_text(canonical)


__all__ = ["sha256_bytes", "sha256_json", "sha256_text"]
