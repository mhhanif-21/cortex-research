"""Port repositori exclusion yang wajib diinjeksi secara eksplisit di runtime."""

from abc import ABC, abstractmethod
from typing import Optional
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding


class ExclusionRepositoryNotConfiguredError(RuntimeError):
    """Dilempar saat repositori exclusion belum dibinding pada composition root."""


class ExclusionRepository(ABC):
    """Kontrak penyimpanan exclusion paper per tenant dan user."""

    @abstractmethod
    def add_exclusion(self, tenant_id: str, user_id: str, paper_id: str, reason: str) -> None:
        """Mencatat exclusion paper untuk pasangan tenant dan user."""

    @abstractmethod
    def remove_exclusion(self, tenant_id: str, user_id: str, paper_id: str) -> None:
        """Menghapus exclusion paper untuk pasangan tenant dan user."""


_exclusion_repo: Optional[ExclusionRepository] = None


def get_exclusion_repo() -> ExclusionRepository:
    """Mengembalikan repositori exclusion yang sudah dibinding secara eksplisit."""

    repository = get_runtime_binding("exclusion_repo", _exclusion_repo)
    if repository is None:
        raise ExclusionRepositoryNotConfiguredError("Exclusion repository is not configured")
    return repository


def set_exclusion_repo(repo: Optional[ExclusionRepository]) -> None:
    """Membinding atau membersihkan repositori exclusion pada composition root."""

    global _exclusion_repo
    if set_runtime_binding("exclusion_repo", repo):
        return
    _exclusion_repo = repo
