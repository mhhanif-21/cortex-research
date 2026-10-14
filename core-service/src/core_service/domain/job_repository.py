"""Port repositori job yang wajib diinjeksi secara eksplisit di runtime."""

from abc import ABC, abstractmethod
from typing import Optional

from contracts.api.v1.jobs import Job
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding


class JobRepositoryNotConfiguredError(RuntimeError):
    """Dilempar saat repositori job belum dibinding pada composition root."""


class JobRepository(ABC):
    """Kontrak pembacaan job untuk endpoint status pekerjaan."""

    @abstractmethod
    def get_job(self, tenant_id: str, job_id: str) -> Optional[Job]:
        """Mengembalikan job dalam scope tenant atau None bila tidak ditemukan."""


_job_repo: Optional[JobRepository] = None


def get_job_repo() -> JobRepository:
    """Mengembalikan repositori job yang sudah dibinding secara eksplisit."""

    repository = get_runtime_binding("job_repo", _job_repo)
    if repository is None:
        raise JobRepositoryNotConfiguredError("Job repository is not configured")
    return repository


def set_job_repo(repo: Optional[JobRepository]) -> None:
    """Membinding atau membersihkan repositori job pada composition root."""

    global _job_repo
    if set_runtime_binding("job_repo", repo):
        return
    _job_repo = repo
