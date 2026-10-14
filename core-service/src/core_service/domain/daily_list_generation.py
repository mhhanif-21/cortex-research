"""Port dan provider layanan generate batch daftar harian."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from typing import Optional
from uuid import UUID

from contracts.api.v1.daily_generation import DailyListGenerateResponse
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding


class DailyListGenerationNotConfiguredError(RuntimeError):
    """Dibangkitkan saat kapabilitas generate batch belum memiliki adapter."""


class DailyListNotFoundError(RuntimeError):
    """Dibangkitkan saat daftar harian tidak ditemukan pada scope pengguna."""


class DailyListUnknownPaperError(RuntimeError):
    """Dibangkitkan saat paper terpilih bukan bagian dari daftar harian."""


class DailyListGenerationConflictError(RuntimeError):
    """Dibangkitkan saat paper tidak lagi memenuhi syarat generate laporan."""


class DailyListGenerationRepository(ABC):
    """Port transaksi generate batch daftar harian beserta exclusion sisanya."""

    @abstractmethod
    async def generate(
        self,
        *,
        tenant_id: str,
        user_id: str,
        local_date: date,
        paper_ids: list[UUID],
        pipeline_version: Optional[str],
        idempotency_key: str,
        correlation_id: UUID,
    ) -> DailyListGenerateResponse:
        """Membangkitkan laporan untuk daftar paper harian pengguna."""
        raise NotImplementedError


_daily_list_generation_repo: Optional[DailyListGenerationRepository] = None


def get_daily_list_generation_repo() -> DailyListGenerationRepository:
    """Mengembalikan adapter generate batch yang terikat pada composition root."""
    repository = get_runtime_binding("daily_list_generation_repo", _daily_list_generation_repo)
    if repository is None:
        raise DailyListGenerationNotConfiguredError("Daily list generation repository is not configured")
    return repository


def set_daily_list_generation_repo(repo: Optional[DailyListGenerationRepository]) -> None:
    """Mengikat atau membersihkan adapter generate batch daftar harian."""
    global _daily_list_generation_repo
    if set_runtime_binding("daily_list_generation_repo", repo):
        return
    _daily_list_generation_repo = repo


__all__ = [
    "DailyListGenerationConflictError",
    "DailyListGenerationNotConfiguredError",
    "DailyListGenerationRepository",
    "DailyListNotFoundError",
    "DailyListUnknownPaperError",
    "get_daily_list_generation_repo",
    "set_daily_list_generation_repo",
]
