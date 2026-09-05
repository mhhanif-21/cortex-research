from abc import ABC, abstractmethod
from typing import Optional
from datetime import date
from contracts.api.v1.papers import PaperPage, DailyList
from core_service.domain.paper import Paper, PaperStatus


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
        raise NotImplementedError

    @abstractmethod
    async def get_paper(self, tenant_id: str, user_id: str, paper_id: str):
        raise NotImplementedError

    @abstractmethod
    async def get_daily_list(self, tenant_id: str, user_id: str, local_date: date) -> Optional[DailyList]:
        raise NotImplementedError

    @abstractmethod
    async def get_pending_papers(
        self, tenant_id: str, user_id: str, cursor: Optional[str], page_size: int
    ) -> PaperPage:
        raise NotImplementedError

    @abstractmethod
    async def get_recent_rejected_papers(
        self, tenant_id: str, user_id: str, cursor: Optional[str], page_size: int
    ) -> PaperPage:
        raise NotImplementedError

    @abstractmethod
    async def list_papers_by_status(
        self, tenant_id: str, user_id: str, status: str, cursor: Optional[str] = None, page_size: int = 25
    ) -> PaperPage:
        raise NotImplementedError

class PaperRepository(ABC):
    @abstractmethod
    def list_papers(self, tenant_id: str, cursor: Optional[str], page_size: int) -> PaperPage:
        pass

    @abstractmethod
    def get_paper(self, tenant_id: str, paper_id: str) -> Optional[Paper]:
        pass

    @abstractmethod
    def save(self, paper: Paper) -> None:
        pass

    @abstractmethod
    def get_daily_list(self, tenant_id: str, local_date: date) -> Optional[DailyList]:
        pass

    @abstractmethod
    def get_recent_rejected_papers(self, tenant_id: str, user_id: str, days: int = 7) -> list[Paper]:
        pass

    @abstractmethod
    def get_pending_papers(self, tenant_id: str, user_id: str) -> list[Paper]:
        pass

    @abstractmethod
    def get_paper_by_arxiv_id(self, tenant_id: str, arxiv_id: str) -> Optional[Paper]:
        pass

class MockPaperRepository(PaperRepository):
    def __init__(self):
        self.papers = {}
        self.daily_lists = {}

    def list_papers(self, tenant_id: str, cursor: Optional[str], page_size: int) -> PaperPage:
        # Simple mock implementation returning an empty page for now
        return PaperPage(items=[], next_cursor=None)
        
    def get_paper(self, tenant_id: str, paper_id: str) -> Optional[Paper]:
        return self.papers.get((tenant_id, paper_id))

    def save(self, paper: Paper) -> None:
        self.papers[(paper.tenant_id, paper.id)] = paper

    def get_daily_list(self, tenant_id: str, local_date: date) -> Optional[DailyList]:
        return self.daily_lists.get((tenant_id, str(local_date)))

    def get_recent_rejected_papers(self, tenant_id: str, user_id: str, days: int = 7) -> list[Paper]:
        # Simple mock that just returns all rejected papers for the user
        rejected = []
        for (t_id, p_id), paper in self.papers.items():
            if t_id == tenant_id and paper.user_id == user_id and paper.status == PaperStatus.REJECTED:
                rejected.append(paper)
        return rejected

    def get_pending_papers(self, tenant_id: str, user_id: str) -> list[Paper]:
        deferred = []
        for (t_id, p_id), paper in self.papers.items():
            if t_id == tenant_id and paper.user_id == user_id and paper.status == PaperStatus.DEFERRED:
                deferred.append(paper)
        # Mocking "newest first" by simply returning the reversed list
        # since python dicts preserve insertion order (mocking chronological order of saves)
        return list(reversed(deferred))

    def get_paper_by_arxiv_id(self, tenant_id: str, arxiv_id: str) -> Optional[Paper]:
        for (t_id, p_id), paper in self.papers.items():
            if t_id == tenant_id and paper.arxiv_id == arxiv_id:
                return paper
        return None

_repo: Optional[PaperRepository] = None
_paper_read_repo: Optional[AsyncPaperReadRepository] = None

def get_paper_repo() -> PaperRepository:
    if _repo is None:
        raise PaperRepositoryNotConfiguredError("Legacy paper repository is not configured")
    return _repo

def set_paper_repo(repo: Optional[PaperRepository]) -> None:
    """Inject the legacy repository explicitly for local/test-only capabilities."""
    global _repo
    _repo = repo


def get_paper_read_repo() -> AsyncPaperReadRepository:
    """Return the explicitly bound durable paper/daily adapter."""
    if _paper_read_repo is None:
        raise PaperRepositoryNotConfiguredError("Paper/daily read repository is not configured")
    return _paper_read_repo


def set_paper_read_repo(repo: Optional[AsyncPaperReadRepository]) -> None:
    """Bind or clear the durable paper/daily adapter at the composition root."""
    global _paper_read_repo
    _paper_read_repo = repo
