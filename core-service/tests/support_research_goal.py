from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from abc import ABC, abstractmethod

class ResearchGoal(BaseModel):
    """
    Research goals are versioned (archived rather than updated).
    Why it is versioned (BIZ-003):
    Historical ML scores, LLM inferences, and old generated reports were produced 
    under the context of a specific research goal. By keeping old versions via 
    effective_from/effective_to, we can trace back why an old report was rated 
    highly at that specific time, even if the user has since changed their focus.
    """
    id: str
    tenant_id: str
    user_id: str
    goal_text: str
    effective_from: datetime
    effective_to: Optional[datetime] = None
    version: int

    def archive(self, timestamp: datetime):
        self.effective_to = timestamp

    def is_active(self) -> bool:
        return self.effective_to is None

class ResearchGoalRepository(ABC):
    @abstractmethod
    def save(self, goal: ResearchGoal) -> None:
        pass

    @abstractmethod
    def get_active(self, tenant_id: str, user_id: str) -> Optional[ResearchGoal]:
        pass
