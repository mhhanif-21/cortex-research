"""Deteksi dominasi Bahasa Indonesia untuk keluaran format laporan."""

from __future__ import annotations

import re


LANGUAGE_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+")
INDONESIAN_LANGUAGE_MARKERS = frozenset(
    {
        "adalah", "agar", "akan", "antara", "atau", "bahwa", "bagi", "berdasarkan", "dalam", "dan",
        "dari", "dengan", "hasil", "ini", "juga", "karena", "laporan", "melalui", "oleh", "pada",
        "penelitian", "sebagai", "serta", "tersebut", "untuk", "yang",
    }
)
ENGLISH_LANGUAGE_MARKERS = frozenset(
    {
        "across", "and", "are", "between", "for", "from", "into", "is", "of", "that", "the", "this",
        "under", "using", "was", "were", "while", "which", "with",
    }
)


def is_indonesian_text(text: str) -> bool:
    """Menilai dominasi kata fungsi Bahasa Indonesia pada satu teks."""

    tokens = [token.casefold() for token in LANGUAGE_TOKEN_RE.findall(text)]
    indonesian_count = sum(token in INDONESIAN_LANGUAGE_MARKERS for token in tokens)
    english_count = sum(token in ENGLISH_LANGUAGE_MARKERS for token in tokens)
    if english_count == 0:
        return True
    return indonesian_count > 0 and english_count <= indonesian_count * 2 + 4


__all__ = [
    "ENGLISH_LANGUAGE_MARKERS",
    "INDONESIAN_LANGUAGE_MARKERS",
    "LANGUAGE_TOKEN_RE",
    "is_indonesian_text",
]
