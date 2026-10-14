"""Port repository baca paper dan daftar harian."""

from abc import ABC, abstractmethod
from typing import Optional
from datetime import date
from contracts.api.v1.papers import PaperPage, DailyList
from core_service.domain.paper import Paper
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding


class PaperRepositoryNotConfiguredError(RuntimeError):
    """Raised when an enabled paper capability has no explicit adapter."""


class PaperConflictError(RuntimeError):
    """Raised when a canonical paper revision already exists in the scope."""


class AsyncPaperReadRepository(ABC):
    """Durable async port used by the production paper/daily read capability."""

    @abstractmethod
    async def list_papers(
        self, tenant_id: str, user_id: str, cursor: Optional[str], page_size: int
    ) -> PaperPage:
        """Mengembalikan satu halaman paper ter-scope memakai keyset pagination."""

        raise NotImplementedError

    @abstractmethod
    async def get_paper(self, tenant_id: str, user_id: str, paper_id: str):
        """Mengembalikan detail satu paper dalam scope tenant dan pengguna."""

        raise NotImplementedError

    @abstractmethod
    async def get_daily_list(self, tenant_id: str, user_id: str, local_date: date) -> Optional[DailyList]:
        """Mengembalikan daftar harian pengguna untuk tanggal lokal tertentu."""

        raise NotImplementedError

    @abstractmethod
    async def get_pending_papers(
        self, tenant_id: str, user_id: str, cursor: Optional[str], page_size: int
    ) -> PaperPage:
        """Mengembalikan satu halaman paper berstatus menunggu triage."""

        raise NotImplementedError

    @abstractmethod
    async def get_recent_rejected_papers(
        self, tenant_id: str, user_id: str, cursor: Optional[str], page_size: int
    ) -> PaperPage:
        """Mengembalikan satu halaman paper yang baru saja ditolak pengguna."""

        raise NotImplementedError

    @abstractmethod
    async def list_papers_by_status(
        self, tenant_id: str, user_id: str, status: str, cursor: Optional[str] = None, page_size: int = 25
    ) -> PaperPage:
        """Mengembalikan satu halaman paper yang disaring berdasarkan status."""

        raise NotImplementedError

class PaperRepository(ABC):
    """Port repository paper sinkron warisan yang hanya dipakai runtime lokal."""

    @abstractmethod
    def list_papers(self, tenant_id: str, cursor: Optional[str], page_size: int) -> PaperPage:
        """Mengembalikan satu halaman paper ter-scope memakai keyset pagination."""

        pass

    @abstractmethod
    def get_paper(self, tenant_id: str, paper_id: str) -> Optional[Paper]:
        """Mengembalikan satu paper atau None bila tidak ditemukan di scope."""

        pass

    @abstractmethod
    def save(self, paper: Paper) -> None:
        """Menyimpan paper baru atau revisi kanonik ke repositori."""

        pass

    @abstractmethod
    def get_daily_list(self, tenant_id: str, local_date: date) -> Optional[DailyList]:
        """Mengembalikan daftar harian tenant untuk tanggal lokal tertentu."""

        pass

    @abstractmethod
    def get_recent_rejected_papers(self, tenant_id: str, user_id: str, days: int = 7) -> list[Paper]:
        """Mengembalikan paper yang ditolak pengguna dalam rentang hari terakhir."""

        pass

    @abstractmethod
    def get_pending_papers(self, tenant_id: str, user_id: str) -> list[Paper]:
        """Mengembalikan seluruh paper berstatus menunggu triage pengguna."""

        pass

    @abstractmethod
    def get_paper_by_arxiv_id(self, tenant_id: str, arxiv_id: str) -> Optional[Paper]:
        """Mengembalikan paper berdasarkan identitas arXiv dalam scope tenant."""

        pass

_repo: Optional[PaperRepository] = None
_paper_read_repo: Optional[AsyncPaperReadRepository] = None

def get_paper_repo() -> PaperRepository:
    """Mengembalikan repository paper warisan atau gagal bila belum dikonfigurasi."""

    repository = get_runtime_binding("legacy_paper_repo", _repo)
    if repository is None:
        raise PaperRepositoryNotConfiguredError("Legacy paper repository is not configured")
    return repository

def set_paper_repo(repo: Optional[PaperRepository]) -> None:
    """Inject the legacy repository explicitly for local/test-only capabilities."""
    global _repo
    if set_runtime_binding("legacy_paper_repo", repo):
        return
    _repo = repo


def get_paper_read_repo() -> AsyncPaperReadRepository:
    """Return the explicitly bound durable paper/daily adapter."""
    repository = get_runtime_binding("paper_read_repo", _paper_read_repo)
    if repository is None:
        raise PaperRepositoryNotConfiguredError("Paper/daily read repository is not configured")
    return repository


def set_paper_read_repo(repo: Optional[AsyncPaperReadRepository]) -> None:
    """Bind or clear the durable paper/daily adapter at the composition root."""
    global _paper_read_repo
    if set_runtime_binding("paper_read_repo", repo):
        return
    _paper_read_repo = repo
