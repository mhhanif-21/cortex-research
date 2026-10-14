"""Port layanan kuota LLM yang wajib diinjeksi secara eksplisit di runtime."""

from abc import ABC, abstractmethod
from typing import Optional
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding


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

    service = get_runtime_binding("quota_service", _quota_service)
    if service is None:
        raise QuotaServiceNotConfiguredError("Quota service is not configured")
    return service


def set_quota_service(service: Optional[QuotaService]) -> None:
    """Membinding atau membersihkan layanan kuota pada composition root."""

    global _quota_service
    if set_runtime_binding("quota_service", service):
        return
    _quota_service = service
