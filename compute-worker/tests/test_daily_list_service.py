import pytest
from datetime import date
from uuid import uuid4
from typing import Optional

from compute_worker.domain.daily_list import DailyList, DailyListItem, DailyListRepository
from compute_worker.service.daily_list_service import DailyListService

class FakeDailyListRepository(DailyListRepository):
    def __init__(self):
        self._lists = {}  # key: (user_id, local_date)
        self._items = {}  # key: (daily_list_id, paper_id)

    async def get_by_date(self, user_id, local_date) -> Optional[DailyList]:
        return self._lists.get((user_id, local_date))

    async def save_daily_list(self, daily_list: DailyList) -> DailyList:
        key = (daily_list.user_id, daily_list.local_date)
        self._lists[key] = daily_list
        return daily_list

    async def add_item(self, item: DailyListItem) -> bool:
        key = (item.daily_list_id, item.paper_id)
        if key in self._items:
            return False
        self._items[key] = item
        
        # update aggregate in memory for tests
        list_key = (item.user_id, next(l.local_date for l in self._lists.values() if l.id == item.daily_list_id))
        dl = self._lists[list_key]
        new_dl = DailyList(
            id=dl.id,
            tenant_id=dl.tenant_id,
            user_id=dl.user_id,
            local_date=dl.local_date,
            status=dl.status,
            items=dl.items + [item]
        )
        self._lists[list_key] = new_dl
        
        return True

@pytest.fixture
def repo():
    return FakeDailyListRepository()

@pytest.fixture
def service(repo):
    return DailyListService(repository=repo)

@pytest.mark.asyncio
async def test_create_daily_list_once(service):
    """TC-001: create daily list once per user/date (idempotent)"""
    tenant_id = uuid4()
    user_id = uuid4()
    d = date(2024, 1, 1)

    dl1 = await service.get_or_create_daily_list(tenant_id, user_id, d)
    dl2 = await service.get_or_create_daily_list(tenant_id, user_id, d)

    assert dl1.id == dl2.id

@pytest.mark.asyncio
async def test_add_unique_candidate(service):
    """TC-002: add unique candidate"""
    tenant_id = uuid4()
    user_id = uuid4()
    d = date(2024, 1, 1)
    p1 = uuid4()
    p2 = uuid4()

    dl = await service.populate_daily_list(tenant_id, user_id, d, [p1, p2])
    
    assert dl.status == "active"
    assert len(dl.items) == 2
    assert dl.items[0].paper_id == p1
    assert dl.items[0].rank == 1
    assert dl.items[1].paper_id == p2
    assert dl.items[1].rank == 2

@pytest.mark.asyncio
async def test_duplicate_candidate_ignored(service):
    """TC-003: duplicate candidate ignored/rejected"""
    tenant_id = uuid4()
    user_id = uuid4()
    d = date(2024, 1, 1)
    p1 = uuid4()
    
    # Intentionally provide duplicate paper ID in candidates
    dl = await service.populate_daily_list(tenant_id, user_id, d, [p1, p1])
    
    assert len(dl.items) == 1
    assert dl.items[0].paper_id == p1
    assert dl.items[0].rank == 1
    
    # Try adding again directly
    added = await service.add_candidate(dl.id, tenant_id, user_id, p1, rank=2)
    assert added is False

@pytest.mark.asyncio
async def test_empty_success_recorded(service):
    """TC-004: empty-success recorded"""
    tenant_id = uuid4()
    user_id = uuid4()
    d = date(2024, 1, 1)
    
    dl = await service.populate_daily_list(tenant_id, user_id, d, [])
    
    assert dl.status == "empty_success"
    assert len(dl.items) == 0
