"""E2E resiliensi daily discovery: degradasi slot, pointer fallback, dan exclusion."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.job import Job, JobStatus
from compute_worker.service.daily_discovery import (
    AsyncpgDailyDiscoveryRepository,
    DailyDiscoveryService,
)
from tests.e2e import fakes, seed


JAKARTA = ZoneInfo("Asia/Jakarta")
FIXED_NOW = datetime(2026, 8, 30, 8, 0, tzinfo=timezone.utc)


class _RecordingAdapter:
    """ArxivPort rekaman deterministik untuk menguji urutan jendela fallback."""

    def __init__(self, *, candidates: int = 0) -> None:
        self.candidates = candidates
        self.windows: list[tuple[datetime, datetime]] = []
        self.categories: list[str] = []

    async def search_arxiv(self, request) -> SearchOutput:
        self.windows.append((request.date_from, request.date_to))
        self.categories.append(request.category_key)
        now = datetime.now(timezone.utc)
        results = [
            RawCandidate(
                arxiv_id=f"2601.{index:05d}",
                revision="v1",
                title=f"Recorded paper {index}",
                abstract=f"Recorded abstract {index}",
                published_at=now,
                source_url=f"https://arxiv.org/abs/2601.{index:05d}",
                search_rank=index,
                authors=["Cortex Tester"],
                categories=[],
            )
            for index in range(1, self.candidates + 1)
        ]
        return SearchOutput(candidates=results, query_hash=request.query_hash, fetched_at=now)

    async def fetch_arxiv(self, request):
        raise NotImplementedError("daily discovery never fetches source artifacts")


def _job(tenant_id, user_id, *, job_type: str = "daily_fetch") -> Job:
    return Job(
        job_id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        job_type=job_type,
        status=JobStatus.RUNNING,
        correlation_id=uuid4(),
        created_at=FIXED_NOW,
        updated_at=FIXED_NOW,
    )


def _today() -> str:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date().isoformat()


async def _enqueue_daily_fetch(harness, tenant_id, user_id, local_date: str) -> None:
    await seed.enqueue_job(
        harness.pool,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="daily_fetch",
        business_key=f"daily_fetch:{local_date}",
        payload_ref=f"postgres://daily_fetch/{local_date}",
    )


@pytest.mark.asyncio
async def test_unmapped_category_degrades_only_its_own_slot(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id, fetch_time="06:00")
    await seed.seed_daily_slots(
        harness.pool, tenant_id, user_id, names=("Machine Learning", "Totally Unknown Topic")
    )
    harness.discovery_adapter.candidates_per_search = 2

    await _enqueue_daily_fetch(harness, tenant_id, user_id, _today())
    processed = await harness.drain()
    assert processed >= 2

    async with harness.pool.acquire() as connection:
        run_status = await connection.fetchval(
            "SELECT status FROM daily_discovery_runs WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        daily_status = await connection.fetchval(
            "SELECT status FROM daily_lists WHERE tenant_id=$1 AND user_id=$2", tenant_id, user_id
        )
        items = await connection.fetchval(
            "SELECT count(*) FROM daily_list_items WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
    assert run_status == "ranked"
    assert daily_status == "active"
    assert items == 2


@pytest.mark.asyncio
async def test_empty_fallback_windows_persist_pointer_without_repeating_queries(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_daily_slots(harness.pool, tenant_id, user_id, names=("Machine Learning",))
    adapter = _RecordingAdapter(candidates=0)
    service = DailyDiscoveryService(
        repository=AsyncpgDailyDiscoveryRepository(harness.pool),
        arxiv=adapter,
        ranker=fakes.FakeDailyRanker(),
    )
    job = _job(tenant_id, user_id)

    first = await service.fetch(job, now=FIXED_NOW)
    assert not first.already_completed
    assert len(adapter.windows) == 25
    first_windows = list(adapter.windows)
    first_pointer = await harness.pool.fetchval(
        "SELECT historical_pointer_month FROM topic_slots WHERE tenant_id=$1 AND user_id=$2 AND is_active",
        tenant_id,
        user_id,
    )
    assert first_pointer is not None
    assert first_pointer < FIXED_NOW.date()

    adapter.windows.clear()
    second_now = FIXED_NOW + timedelta(days=1)
    second = await service.fetch(job.model_copy(update={"job_id": uuid4()}), now=second_now)
    assert not second.already_completed
    assert len(adapter.windows) == 25
    fallback_windows = adapter.windows[1:]
    assert fallback_windows[0][1].date() == first_pointer
    assert all(end.date() <= first_pointer for _, end in fallback_windows)
    second_pointer = await harness.pool.fetchval(
        "SELECT historical_pointer_month FROM topic_slots WHERE tenant_id=$1 AND user_id=$2 AND is_active",
        tenant_id,
        user_id,
    )
    assert second_pointer is not None and second_pointer < first_pointer

    ranked = await service.rank(
        _job(tenant_id, user_id, job_type="rank_candidates"), now=second_now
    )
    assert ranked.selected_count == 0
    daily_status = await harness.pool.fetchval(
        "SELECT status FROM daily_lists WHERE tenant_id=$1 AND user_id=$2", tenant_id, user_id
    )
    assert daily_status == "empty_success"


@pytest.mark.asyncio
async def test_excluded_candidate_is_replaced_by_next_ranked_candidate(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_daily_slots(harness.pool, tenant_id, user_id, names=("Machine Learning",))
    service = DailyDiscoveryService(
        repository=AsyncpgDailyDiscoveryRepository(harness.pool),
        arxiv=_RecordingAdapter(candidates=3),
        ranker=fakes.FakeDailyRanker(),
    )
    job = _job(tenant_id, user_id)
    await service.fetch(job, now=FIXED_NOW)

    paper_ids = await seed.seed_papers(harness.pool, tenant_id, user_id, arxiv_ids=("2601.00001",))
    await harness.pool.execute(
        "INSERT INTO exclusions(id,tenant_id,user_id,paper_id,reason) VALUES($1,$2,$3,$4,'user rejected')",
        uuid4(),
        tenant_id,
        user_id,
        paper_ids[0],
    )

    ranked = await service.rank(_job(tenant_id, user_id, job_type="rank_candidates"), now=FIXED_NOW)

    assert ranked.selected_count == 2
    published = await harness.pool.fetch(
        """SELECT paper.arxiv_id, item.rank FROM daily_list_items item
           JOIN papers paper ON paper.id=item.paper_id
           WHERE item.tenant_id=$1 AND item.user_id=$2
           ORDER BY item.rank""",
        tenant_id,
        user_id,
    )
    assert [(row["arxiv_id"], row["rank"]) for row in published] == [
        ("2601.00002", 1),
        ("2601.00003", 2),
    ]


@pytest.mark.asyncio
async def test_publish_rechecks_exclusion_and_continues_to_next_candidate(harness, monkeypatch):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_daily_slots(harness.pool, tenant_id, user_id, names=("Machine Learning",))
    repository = AsyncpgDailyDiscoveryRepository(harness.pool)
    service = DailyDiscoveryService(
        repository=repository,
        arxiv=_RecordingAdapter(candidates=3),
        ranker=fakes.FakeDailyRanker(),
    )
    job = _job(tenant_id, user_id)
    await service.fetch(job, now=FIXED_NOW)

    paper_ids = await seed.seed_papers(harness.pool, tenant_id, user_id, arxiv_ids=("2601.00001",))
    await harness.pool.execute(
        "INSERT INTO exclusions(id,tenant_id,user_id,paper_id,reason) VALUES($1,$2,$3,$4,'user rejected')",
        uuid4(),
        tenant_id,
        user_id,
        paper_ids[0],
    )

    async def _skip_rank_filter(*, job, candidates):
        return list(candidates)

    monkeypatch.setattr(repository, "filter_excluded", _skip_rank_filter)
    ranked = await service.rank(_job(tenant_id, user_id, job_type="rank_candidates"), now=FIXED_NOW)

    assert ranked.selected_count == 2
    published = await harness.pool.fetch(
        """SELECT paper.arxiv_id, item.rank FROM daily_list_items item
           JOIN papers paper ON paper.id=item.paper_id
           WHERE item.tenant_id=$1 AND item.user_id=$2
           ORDER BY item.rank""",
        tenant_id,
        user_id,
    )
    assert [(row["arxiv_id"], row["rank"]) for row in published] == [
        ("2601.00002", 1),
        ("2601.00003", 2),
    ]


@pytest.mark.asyncio
async def test_user_without_categories_gets_no_default_slots(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id, fetch_time="06:00")

    await _enqueue_daily_fetch(harness, tenant_id, user_id, _today())
    processed = await harness.drain()
    assert processed >= 2

    async with harness.pool.acquire() as connection:
        categories = await connection.fetchval(
            "SELECT count(*) FROM categories WHERE tenant_id=$1 AND user_id=$2", tenant_id, user_id
        )
        slots = await connection.fetchval(
            "SELECT count(*) FROM topic_slots WHERE tenant_id=$1 AND user_id=$2", tenant_id, user_id
        )
        run_status = await connection.fetchval(
            "SELECT status FROM daily_discovery_runs WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        daily_status = await connection.fetchval(
            "SELECT status FROM daily_lists WHERE tenant_id=$1 AND user_id=$2", tenant_id, user_id
        )
    assert categories == 0
    assert slots == 0
    assert run_status == "ranked"
    assert daily_status == "empty_success"
