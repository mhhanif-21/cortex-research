from datetime import date, datetime, timezone
from uuid import UUID
from typing import List, Optional

from compute_worker.domain.daily_list import DailyList, DailyListItem, DailyListRepository

class DailyListService:
    def __init__(self, repository: DailyListRepository):
        self.repository = repository

    async def get_or_create_daily_list(self, tenant_id: UUID, user_id: UUID, local_date: date) -> DailyList:
        """
        Ensures a DailyList exists for the user on the given date (idempotent).
        """
        existing_list = await self.repository.get_by_date(user_id, local_date)
        if existing_list:
            return existing_list

        new_list = DailyList(
            tenant_id=tenant_id,
            user_id=user_id,
            local_date=local_date
        )
        # Attempt to save. If there's a concurrent creation, the repo should handle it 
        # (in production, we'd rely on unique constraint and catch the exception to re-fetch).
        return await self.repository.save_daily_list(new_list)

    async def add_candidate(self, daily_list_id: UUID, tenant_id: UUID, user_id: UUID, 
                            paper_id: UUID, rank: int, topic_slot_id: Optional[UUID] = None) -> bool:
        """
        Adds a candidate to the list. Returns True if added, False if it was a duplicate.
        """
        item = DailyListItem(
            tenant_id=tenant_id,
            user_id=user_id,
            daily_list_id=daily_list_id,
            paper_id=paper_id,
            rank=rank,
            topic_slot_id=topic_slot_id,
            offered_at=datetime.now(timezone.utc)
        )
        return await self.repository.add_item(item)

    async def populate_daily_list(self, tenant_id: UUID, user_id: UUID, local_date: date, candidates: List[UUID]) -> DailyList:
        """
        High level orchestrator to populate a daily list for a user.
        If candidates list is empty, it marks success/empty.
        """
        daily_list = await self.get_or_create_daily_list(tenant_id, user_id, local_date)
        
        if not candidates:
            # Mark list as empty-success.
            # We construct a new list because it's frozen in Pydantic.
            daily_list = DailyList(
                id=daily_list.id,
                tenant_id=daily_list.tenant_id,
                user_id=daily_list.user_id,
                local_date=daily_list.local_date,
                status="empty_success",
                items=daily_list.items
            )
            await self.repository.save_daily_list(daily_list)
            return daily_list

        rank = 1
        for paper_id in candidates:
            added = await self.add_candidate(
                daily_list_id=daily_list.id,
                tenant_id=tenant_id,
                user_id=user_id,
                paper_id=paper_id,
                rank=rank
            )
            # Only increment rank if it actually got added (was not a duplicate)
            if added:
                rank += 1
                
        # Re-fetch or return state
        return await self.repository.get_by_date(user_id, local_date) or daily_list
