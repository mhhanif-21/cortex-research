from datetime import date, datetime
from typing import Optional, List
from uuid import UUID, uuid4
from pydantic import BaseModel, Field, ConfigDict
from abc import ABC, abstractmethod

class DailyListItem(BaseModel):
    """
    Candidate paper offered to the user in a DailyList.
    """
    model_config = ConfigDict(frozen=True)
    
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    user_id: UUID
    daily_list_id: UUID
    paper_id: UUID
    topic_slot_id: Optional[UUID] = None
    rank: int
    offered_at: datetime
    triage_state: str = "offered"

class DailyList(BaseModel):
    """
    Aggregate root for a daily list of papers for a given user.
    """
    model_config = ConfigDict(frozen=True)
    
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    user_id: UUID
    local_date: date
    status: str = "active"
    
    # Internal list of items (kept in memory for aggregation, normally lazily loaded from DB)
    items: List[DailyListItem] = Field(default_factory=list)

class DailyListRepository(ABC):
    """
    Repository port for DailyList persistence.
    """
    
    @abstractmethod
    async def get_by_date(self, user_id: UUID, local_date: date) -> Optional[DailyList]:
        """Fetch the daily list for a user on a specific date."""
        pass

    @abstractmethod
    async def save_daily_list(self, daily_list: DailyList) -> DailyList:
        """Create or update a DailyList aggregate (idempotent for user/date)."""
        pass

    @abstractmethod
    async def add_item(self, item: DailyListItem) -> bool:
        """
        Add a candidate item to the list.
        Returns True if added successfully, False if a duplicate (daily_list_id, paper_id) exists.
        """
        pass
