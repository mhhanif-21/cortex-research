"""E2E tanggal scheduler, discovery, ranking terlambat, dan endpoint riwayat."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.job import Job, JobStatus
from compute_worker.service.daily_discovery import AsyncpgDailyDiscoveryRepository, DailyDiscoveryService
from contracts.daily_scheduling import calculate_next_schedule_times
from tests.e2e import fakes, seed


class _WindowRecorder:
    """Menggantikan jaringan arXiv dan mencatat batas tanggal UTC yang diminta worker."""

    def __init__(self):
        """Menyediakan penyimpanan jendela pencarian untuk assertion kalender."""
        self.windows = []

    async def search_arxiv(self, request):
        """Mengembalikan metadata eksternal yang waktunya berada pada jendela yang diminta."""
        self.windows.append((request.date_from, request.date_to))
        return SearchOutput(query_hash=request.query_hash, fetched_at=request.date_to, candidates=[
            RawCandidate(arxiv_id="2603.12345", revision="v1", title="Timezone boundary paper",
                abstract="Calendar boundary experiment.", published_at=request.date_from + (request.date_to - request.date_from) / 2,
                authors=["Calendar Researcher"], categories=[request.arxiv_category],
                source_url="https://arxiv.org/abs/2603.12345", search_rank=1),
        ])


@pytest.mark.asyncio
@pytest.mark.parametrize("zone,instant,target", [
    ("Asia/Jakarta", "2026-10-21T18:30:00+00:00", "2026-10-22"),
    ("America/Los_Angeles", "2026-10-21T01:00:00+00:00", "2026-10-20"),
    ("America/New_York", "2026-03-09T04:30:00+00:00", "2026-03-09"),
    ("America/New_York", "2026-11-02T05:30:00+00:00", "2026-11-02"),
])
async def test_daily_target_survives_account_timezone_and_late_ranking(harness, zone, instant, target):
    """Fetch dan ranking setelah ganti hari tetap mempublikasikan tanggal lokal target awal."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    await seed.seed_settings(harness.pool, tenant, user, timezone=zone)
    await seed.seed_daily_slots(harness.pool, tenant, user, names=("Machine Learning",))
    now = datetime.fromisoformat(instant)
    adapter = _WindowRecorder()
    service = DailyDiscoveryService(repository=AsyncpgDailyDiscoveryRepository(harness.pool),
        arxiv=adapter, ranker=fakes.FakeDailyRanker())
    job = Job(job_id=uuid4(), tenant_id=tenant, user_id=user, job_type="daily_fetch",
        status=JobStatus.RUNNING, correlation_id=uuid4(), created_at=now, updated_at=now,
        business_key=f"daily_fetch:{target}")
    fetched = await service.fetch(job, now=now)
    assert fetched.local_date.isoformat() == target
    assert adapter.windows[0][0].astimezone(ZoneInfo(zone)).date().isoformat() == target
    assert adapter.windows[0][0].astimezone(ZoneInfo(zone)).hour == 0
    rank_job = job.model_copy(update={"id": uuid4(), "type": "rank_candidates",
        "business_key": f"daily-discovery:{target}"})
    ranked = await service.rank(rank_job, now=now + timedelta(days=1))
    assert ranked.local_date.isoformat() == target
    response = await harness.core.get(f"/v1/daily-lists/{target}", headers=harness.auth_headers(user))
    assert response.status_code == 200, response.text
    assert response.json()["local_date"] == target
    assert len(response.json()["items"]) == 1
    # Scheduler memakai resolver zona yang sama saat menghitung target fetch berikutnya.
    schedule = calculate_next_schedule_times(fetch_time=now.astimezone(ZoneInfo(zone)).time().replace(tzinfo=None),
        reminder_time=now.time().replace(tzinfo=None), user_timezone=zone, now_utc=now)
    assert schedule["daily_fetch"][1] == ranked.local_date + timedelta(days=1)
