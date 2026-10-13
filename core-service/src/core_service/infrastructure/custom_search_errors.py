"""Error domain untuk kapabilitas pencarian kustom sesuai permintaan."""

from __future__ import annotations


class CustomSearchError(ValueError):
    """Error dasar untuk operasi pencarian kustom yang tidak valid atau tidak tersedia."""


class InvalidCategoryError(CustomSearchError):
    """Dibangkitkan ketika kategori yang diminta tidak ada pada katalog yang diizinkan."""


class NoResultsError(CustomSearchError):
    """Dibangkitkan ketika tidak ada kandidat yang lolos penyaringan pencarian."""


class UnknownCandidateError(CustomSearchError):
    """Dibangkitkan ketika ID kandidat terpilih bukan bagian dari sesi pencarian."""


class ExpiredSessionError(CustomSearchError):
    """Dibangkitkan ketika sesi pencarian kustom melewati masa berlakunya."""


class CustomSearchQuotaError(CustomSearchError):
    """Dibangkitkan ketika kuota harian generate custom search tidak mencukupi."""
