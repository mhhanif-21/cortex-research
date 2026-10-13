"""Port layanan kuota LLM yang wajib diinjeksi secara eksplisit di runtime."""

from abc import ABC, abstractmethod
from typing import Optional


class QuotaServiceNotConfiguredError(RuntimeError):
    """Dilempar saat layanan kuota belum dibinding pada composition root."""


class QuotaService(ABC):
    """Kontrak pemeriksaan kuota LLM per tenant."""

    @abstractmethod
    def has_llm_quota(self, tenant_id: str) -> bool:
        """Mengembalikan True bila tenant masih memiliki kuota LLM."""


_quota_service: Optional[QuotaService] = None


def get_quota_service() -> QuotaService:
    """Mengembalikan layanan kuota yang sudah dibinding secara eksplisit."""

    if _quota_service is None:
        raise QuotaServiceNotConfiguredError("Quota service is not configured")
    return _quota_service


def set_quota_service(service: Optional[QuotaService]) -> None:
    """Membinding atau membersihkan layanan kuota pada composition root."""

    global _quota_service
    _quota_service = service
