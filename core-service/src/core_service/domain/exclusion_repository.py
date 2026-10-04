from abc import ABC, abstractmethod
from typing import Optional

class ExclusionRepository(ABC):
    @abstractmethod
    def add_exclusion(self, tenant_id: str, user_id: str, paper_id: str, reason: str) -> None:
        pass

    @abstractmethod
    def remove_exclusion(self, tenant_id: str, user_id: str, paper_id: str) -> None:
        pass

class MockExclusionRepository(ExclusionRepository):
    def __init__(self):
        self.exclusions = set()

    def add_exclusion(self, tenant_id: str, user_id: str, paper_id: str, reason: str) -> None:
        self.exclusions.add((tenant_id, user_id, paper_id))

    def remove_exclusion(self, tenant_id: str, user_id: str, paper_id: str) -> None:
        if (tenant_id, user_id, paper_id) in self.exclusions:
            self.exclusions.remove((tenant_id, user_id, paper_id))

_exclusion_repo: Optional[ExclusionRepository] = MockExclusionRepository()

def get_exclusion_repo() -> ExclusionRepository:
    global _exclusion_repo
    if not _exclusion_repo:
        _exclusion_repo = MockExclusionRepository()
    return _exclusion_repo

def set_exclusion_repo(repo: Optional[ExclusionRepository]):
    global _exclusion_repo
    _exclusion_repo = repo
