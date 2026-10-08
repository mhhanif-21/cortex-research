"""Pemeriksaan angka deterministik pengganti prompt verifikasi Format 07.

Modul ini memastikan setiap angka keluaran berasal dari PAPER_TEXT tanpa
memanggil LLM, termasuk toleransi pemisah ribuan LaTeX dan biasa.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Sequence


NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])\d[\d.,]*(?![A-Za-z0-9])")
THOUSANDS_PATTERNS: tuple[str, ...] = ("{,}", "\\,", ",")


def normalize_number_token(token: str) -> str:
    """Membersihkan tanda baca tepi agar token angka dapat dicocokkan persis."""

    return token.strip(".,")


def find_number_tokens(text: str) -> list[str]:
    """Mengambil seluruh token angka dari satu teks keluaran atau sumber."""

    tokens = [normalize_number_token(match.group(0)) for match in NUMBER_TOKEN_RE.finditer(text)]
    return [token for token in tokens if token]


def _compact_text(text: str) -> str:
    """Membuang pemisah ribuan agar pencocokan angka toleran format."""

    compact = text
    for pattern in THOUSANDS_PATTERNS:
        compact = compact.replace(pattern, "")
    return compact


def number_in_text(token: str, text: str) -> bool:
    """Menilai apakah token angka muncul di teks, termasuk variasi pemisah ribuan."""

    if token in text:
        return True
    return token.replace(",", "") in _compact_text(text)


def unsupported_numbers(text: str, allowed_text: str) -> list[str]:
    """Mengembalikan angka unik pada teks yang tidak ada di teks sumber diizinkan."""

    tokens: list[str] = []
    for token in find_number_tokens(text):
        if number_in_text(token, allowed_text):
            continue
        if token not in tokens:
            tokens.append(token)
    return tokens


def check_number_files(output_path: Path, source_path: Path) -> list[str]:
    """Membaca berkas keluaran dan sumber lalu mengembalikan angka yang tidak ada di sumber."""

    output_text = output_path.read_text(encoding="utf-8")
    source_text = source_path.read_text(encoding="utf-8")
    return unsupported_numbers(output_text, source_text)


def format_findings(findings: Sequence[str]) -> str:
    """Memformat daftar angka asing menjadi teks laporan satu baris per angka."""

    if not findings:
        return "NONE"
    return "\n".join(f"- {token}" for token in findings)


__all__ = [
    "check_number_files",
    "find_number_tokens",
    "format_findings",
    "normalize_number_token",
    "number_in_text",
    "unsupported_numbers",
]
