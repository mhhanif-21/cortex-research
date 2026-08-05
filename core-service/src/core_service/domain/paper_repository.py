from abc import ABC, abstractmethod
from typing import Optional
from datetime import date
from contracts.api.v1.papers import PaperPage, Paper, DailyList

class PaperRepository(ABC):
    @abstractmethod
    def list_papers(self, tenant_id: str, cursor: Optional[str], page_size: int) -> PaperPage:
        pass
        
    @abstractmethod
    def get_paper(self, tenant_id: str, paper_id: str) -> Optional[Paper]:
        pass

    @abstractmethod
    def get_daily_list(self, tenant_id: str, local_date: date) -> Optional[DailyList]:
        pass

class MockPaperRepository(PaperRepository):
    def __init__(self):
        self.papers = {}
        self.daily_lists = {}

    def list_papers(self, tenant_id: str, cursor: Optional[str], page_size: int) -> PaperPage:
        # Simple mock implementation
        tenant_papers = [p for _, p in self.papers.items()]
        return PaperPage(items=tenant_papers, next_cursor=None)
        
    def get_paper(self, tenant_id: str, paper_id: str) -> Optional[Paper]:
        return self.papers.get(paper_id)

    def get_daily_list(self, tenant_id: str, local_date: date) -> Optional[DailyList]:
        return self.daily_lists.get(str(local_date))

_repo = MockPaperRepository()

def get_paper_repo() -> PaperRepository:
    return _repo

def set_paper_repo(repo: Optional[PaperRepository]):
    global _repo
    _repo = repo if repo is not None else MockPaperRepository()
