"""Verifikasi penghitung arXiv: kueri unik, jadwal, persistensi, isolasi, dan kegagalan."""

import asyncio
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest

from contracts.arxiv_count_scheduling import (
    load_active_arxiv_scope, lock_arxiv_count_scope, sync_arxiv_count_schedule,
)
from compute_worker.domain.arxiv import ArxivMalformedDataError, ArxivUpstreamError
from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext
from compute_worker.integration.arxiv_daily_count_adapter import ArxivDailyCountAdapter
from compute_worker.integration.arxiv_daily_count_adapter import ArxivAnnouncementCounts
from compute_worker.repository.job_enqueue import enqueue_job
from compute_worker.service.arxiv_daily_counter import ArxivDailyCountJobHandler
from compute_worker.service.schedule_reconciler import reconcile_active_schedules
from tests.e2e import seed


def announcement_batch(total: int, codes: tuple[str, ...]) -> ArxivAnnouncementCounts:
    """Membentuk hasil RSS valid untuk cakupan adapter pengganti pada uji handler."""
    return ArxivAnnouncementCounts(
        announcement_date=date(2026, 10, 12), source_timezone="America/New_York", total_unique=total,
        category_counts={code: (total if index == 0 else 0) for index, code in enumerate(codes)},
        data_status="fresh" if total else "no_announcement", is_complete=True,
    )


def counter_job(tenant, user, now) -> Job:
    """Membentuk job kanonik untuk eksekusi handler pada database nyata."""
    return Job(
        job_id=uuid4(), tenant_id=tenant, user_id=user, job_type="arxiv_daily_count",
        status="queued", correlation_id=uuid4(), created_at=now, updated_at=now,
    )


def job_context(now) -> JobContext:
    """Membentuk deadline eksekusi terbatas untuk handler penghitung."""
    return JobContext(worker_id="counter-test", correlation_id=uuid4(), deadline=now + timedelta(minutes=5))


async def active_scope(pool, *, names=("Machine Learning",), tz_name="Asia/Jakarta"):
    """Menyemai membership, settings, dan kategori daily aktif dengan repository nyata."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(pool, tenant, user)
    await seed.seed_settings(pool, tenant, user, timezone=tz_name)
    await seed.seed_daily_slots(pool, tenant, user, names=names)
    return tenant, user


def handler(pool, adapter, current):
    """Mengikat handler nyata dengan pengganti batas provider dan jam deterministik."""
    async def pool_provider():
        """Mengembalikan pool PostgreSQL fixture yang telah termigrasi."""
        return pool
    return ArxivDailyCountJobHandler(pool_provider, adapter=adapter, clock=lambda: current[0])


@pytest.mark.asyncio
async def test_adapter_preserves_union_and_local_day_gmt_window():
    """Memastikan total unik tidak dibatasi hasil dan tengah malam Jakarta dikonversi ke GMT."""
    transport = Mock()
    transport._api_url = "https://export.arxiv.org/api/query"
    transport._request_bytes.return_value = b'<feed xmlns:os="http://a9.com/-/spec/opensearch/1.1/"><os:totalResults>421</os:totalResults></feed>'
    assert await ArxivDailyCountAdapter(transport).count_today(
        ("cs.LG", "cs.AI", "cs.LG"), date(2026, 10, 12), "Asia/Jakarta",
    ) == 421
    query = parse_qs(urlsplit(transport._request_bytes.call_args.args[0]).query)
    assert query["search_query"] == ["(cat:cs.AI OR cat:cs.LG) AND submittedDate:[202610111700 TO 202610121659]"]
    assert query["max_results"] == ["1"]


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [
    b"broken", b"<feed/>",
    b'<feed xmlns:os="http://a9.com/-/spec/opensearch/1.1/"><os:totalResults>-1</os:totalResults></feed>',
    b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:os="http://a9.com/-/spec/opensearch/1.1/"><os:totalResults>1</os:totalResults><entry><id>http://arxiv.org/api/errors#invalid_query</id><title>Error</title></entry></feed>',
])
async def test_adapter_rejects_malformed_total_without_synthetic_zero(payload):
    """Menolak XML atau hitungan cacat tanpa menggantikannya dengan nol."""
    transport = Mock(_api_url="https://export.arxiv.org/api/query")
    transport._request_bytes.return_value = payload
    with pytest.raises(ArxivMalformedDataError):
        await ArxivDailyCountAdapter(transport).count_today(("cs.LG",), date(2026, 10, 12), "UTC")


@pytest.mark.asyncio
async def test_hourly_persistence_is_concurrent_idempotent_and_refreshes(db_pool):
    """Memastikan dua job paralel satu jam hanya memanggil provider sekali lalu memperbarui jam berikutnya."""
    tenant, user = await active_scope(db_pool, names=("Machine Learning", "Artificial Intelligence"))
    current = [datetime(2026, 10, 12, 4, 25, tzinfo=timezone.utc)]
    adapter = AsyncMock()
    adapter.count_announcements.side_effect = lambda codes: announcement_batch(42, codes)
    service = handler(db_pool, adapter, current)
    jobs = [counter_job(tenant, user, current[0]) for _ in range(2)]
    results = await asyncio.gather(*(service.handle(job, job_context(current[0])) for job in jobs))
    assert results == [JobOutcome.SUCCEEDED, JobOutcome.SUCCEEDED]
    assert adapter.count_announcements.await_count == 1
    row = await db_pool.fetchrow("SELECT * FROM arxiv_daily_counts")
    assert row["count"] == 42 and row["local_date"] == date(2026, 10, 12)
    assert row["category_codes"] == ["cs.AI", "cs.LG"]
    assert row["updated_at"] == current[0]
    assert await db_pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='arxiv_daily_count'") == 1
    assert await db_pool.fetchval("SELECT next_attempt_at FROM job_queue WHERE job_type='arxiv_daily_count'") == current[0].replace(minute=0) + timedelta(hours=1)
    current[0] += timedelta(hours=1)
    adapter.count_announcements.side_effect = lambda codes: announcement_batch(51, codes)
    await service.handle(jobs[0], job_context(current[0]))
    assert adapter.count_announcements.await_count == 2
    assert await db_pool.fetchval("SELECT count FROM arxiv_daily_counts") == 51


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["failed", "retryable"])
async def test_reconcile_after_unsuccessful_refresh_preserves_next_hour(db_pool, state):
    """Memastikan rekonsiliasi berulang tidak menghapus jadwal penerus kegagalan jam kini."""
    tenant, user = await active_scope(db_pool)
    now = datetime(2026, 10, 12, 4, 25, tzinfo=timezone.utc)
    async with db_pool.acquire() as connection:
        await sync_arxiv_count_schedule(connection, tenant, user, enqueue=enqueue_job, now_utc=now)
        await connection.execute("UPDATE job_queue SET status=$1::job_status WHERE job_type='arxiv_daily_count'", state)
        await sync_arxiv_count_schedule(connection, tenant, user, enqueue=enqueue_job, now_utc=now, next_hour=True)
        await sync_arxiv_count_schedule(connection, tenant, user, enqueue=enqueue_job, now_utc=now)
        await sync_arxiv_count_schedule(connection, tenant, user, enqueue=enqueue_job, now_utc=now)
    assert await db_pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='arxiv_daily_count' AND status='queued'") == 1
    assert await db_pool.fetchval("SELECT next_attempt_at FROM job_queue WHERE job_type='arxiv_daily_count' AND status='queued'") == now.replace(minute=0) + timedelta(hours=1)


@pytest.mark.asyncio
@pytest.mark.parametrize("inactive", ["membership", "category", "archived"])
async def test_inactive_daily_stops_counter_and_removes_future_jobs(db_pool, inactive):
    """Memastikan membership revoked atau nol kategori aktif menghentikan refresh dan jadwal berikutnya."""
    tenant, user = await active_scope(db_pool)
    current = [datetime(2026, 10, 12, 4, 25, tzinfo=timezone.utc)]
    async with db_pool.acquire() as connection:
        await sync_arxiv_count_schedule(connection, tenant, user, enqueue=enqueue_job, now_utc=current[0])
    if inactive == "membership":
        await db_pool.execute("UPDATE memberships SET status='revoked'")
    elif inactive == "category":
        await db_pool.execute("UPDATE topic_slots SET is_active=false")
    else:
        await db_pool.execute("UPDATE categories SET archived_at=now()")
    adapter = AsyncMock()
    outcome = await handler(db_pool, adapter, current).handle(counter_job(tenant, user, current[0]), job_context(current[0]))
    assert outcome == JobOutcome.CANCELLED
    adapter.count_announcements.assert_not_awaited()
    assert await db_pool.fetchval("SELECT count(*) FROM arxiv_daily_counts") == 0
    assert await db_pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='arxiv_daily_count'") == 0


@pytest.mark.asyncio
async def test_failure_preserves_last_success_and_schedules_next_hour(db_pool):
    """Memastikan kegagalan hulu mempertahankan nilai dan timestamp sukses terakhir."""
    tenant, user = await active_scope(db_pool)
    current = [datetime(2026, 10, 12, 4, 25, tzinfo=timezone.utc)]
    adapter = AsyncMock()
    adapter.count_announcements.side_effect = lambda codes: announcement_batch(17, codes)
    service = handler(db_pool, adapter, current)
    job = counter_job(tenant, user, current[0])
    await service.handle(job, job_context(current[0]))
    before = await db_pool.fetchrow("SELECT count,last_success_at FROM arxiv_daily_counts")
    current[0] += timedelta(hours=1)
    adapter.count_announcements.side_effect = ArxivUpstreamError()
    outcome = await service.handle(job, job_context(current[0]))
    assert outcome.outcome == JobOutcome.RETRYABLE
    assert await db_pool.fetchrow("SELECT count,last_success_at FROM arxiv_daily_counts") == before
    assert await db_pool.fetchval("SELECT data_status FROM arxiv_daily_counts") == "stale"
    assert await db_pool.fetchval("SELECT next_attempt_at FROM job_queue WHERE job_type='arxiv_daily_count'") == current[0].replace(minute=0) + timedelta(hours=1)


@pytest.mark.asyncio
async def test_local_midnight_zero_count_and_tenant_isolation(db_pool):
    """Memastikan nol adalah hasil sah pada hari baru dan tidak menimpa scope lain."""
    tenant, user = await active_scope(db_pool)
    other_tenant, other_user = await active_scope(db_pool)
    current = [datetime(2026, 10, 12, 16, 55, tzinfo=timezone.utc)]
    adapter = AsyncMock()
    adapter.count_announcements.side_effect = lambda codes: announcement_batch(9, codes)
    service = handler(db_pool, adapter, current)
    await service.handle(counter_job(tenant, user, current[0]), job_context(current[0]))
    await service.handle(counter_job(other_tenant, other_user, current[0]), job_context(current[0]))
    current[0] = datetime(2026, 10, 12, 17, 5, tzinfo=timezone.utc)
    adapter.count_announcements.side_effect = lambda codes: announcement_batch(0, codes)
    await service.handle(counter_job(tenant, user, current[0]), job_context(current[0]))
    assert await db_pool.fetchval("SELECT count FROM arxiv_daily_counts WHERE tenant_id=$1 AND local_date=$2", tenant, date(2026, 10, 13)) == 0
    row = await db_pool.fetchrow(
        "SELECT announcement_date,data_status,last_success_at FROM arxiv_daily_counts WHERE tenant_id=$1 AND local_date=$2",
        tenant, date(2026, 10, 13),
    )
    assert row["announcement_date"] == date(2026, 10, 12)
    assert row["data_status"] == "no_announcement" and row["last_success_at"] is not None
    assert await db_pool.fetchval("SELECT count(*) FROM arxiv_daily_counts WHERE tenant_id=$1", other_tenant) == 1


@pytest.mark.asyncio
async def test_reconcile_uses_persisted_dynamic_codes_and_is_idempotent(db_pool):
    """Memastikan rekonsiliasi menyemai job sekali dari kode katalog tersimpan yang dinamis."""
    tenant, user = await active_scope(db_pool)
    await db_pool.execute("UPDATE categories SET name='Dynamic category',description='system:dynamic:cs.NEW'")
    now = datetime(2026, 10, 12, 4, 25, tzinfo=timezone.utc)
    await reconcile_active_schedules(db_pool, now_utc=now)
    await reconcile_active_schedules(db_pool, now_utc=now)
    async with db_pool.acquire() as connection:
        assert await load_active_arxiv_scope(connection, tenant, user) == ("Asia/Jakarta", ("cs.NEW",))
    assert await db_pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='arxiv_daily_count'") == 1


@pytest.mark.asyncio
async def test_lock_wait_crossing_midnight_reads_clock_after_acquisition(db_pool):
    """Memastikan job yang menunggu lock menghitung hari terkini setelah tengah malam lokal."""
    tenant, user = await active_scope(db_pool)
    current = [datetime(2026, 10, 12, 16, 59, tzinfo=timezone.utc)]
    adapter = AsyncMock()
    adapter.count_announcements.side_effect = lambda codes: announcement_batch(7, codes)
    service = handler(db_pool, adapter, current)
    async with db_pool.acquire() as connection:
        async with connection.transaction():
            await lock_arxiv_count_scope(connection, tenant, user)
            task = asyncio.create_task(service.handle(counter_job(tenant, user, current[0]), job_context(current[0])))
            await asyncio.sleep(0.02)
            assert not task.done()
            current[0] = datetime(2026, 10, 12, 17, 1, tzinfo=timezone.utc)
    assert await task == JobOutcome.SUCCEEDED
    adapter.count_announcements.assert_awaited_once_with(("cs.LG",))
    assert await db_pool.fetchval("SELECT next_attempt_at FROM job_queue WHERE job_type='arxiv_daily_count'") == datetime(2026, 10, 12, 18, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_provider_crossing_hour_records_finish_hour_and_next_successor(db_pool):
    """Memastikan waktu respons hulu menentukan timestamp dan jadwal penerus setelah pergantian jam."""
    tenant, user = await active_scope(db_pool)
    current = [datetime(2026, 10, 12, 4, 59, tzinfo=timezone.utc)]
    adapter = AsyncMock()

    async def count_announcements(codes):
        """Mengubah jam fixture saat respons HTTP arXiv diterima."""
        current[0] = datetime(2026, 10, 12, 5, 1, tzinfo=timezone.utc)
        return announcement_batch(17, codes)

    adapter.count_announcements.side_effect = count_announcements
    await handler(db_pool, adapter, current).handle(counter_job(tenant, user, current[0]), job_context(current[0]))
    row = await db_pool.fetchrow("SELECT * FROM arxiv_daily_counts")
    assert row["updated_at"] == current[0]
    assert row["refresh_hour"] == current[0].replace(minute=0)
    assert await db_pool.fetchval("SELECT next_attempt_at FROM job_queue WHERE job_type='arxiv_daily_count'") == datetime(2026, 10, 12, 6, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_category_mutation_serializes_and_keeps_immediate_config_refresh(db_pool):
    """Memastikan perubahan kategori menunggu refresh lalu mempertahankan job konfigurasi baru."""
    tenant, user = await active_scope(db_pool)
    current = [datetime(2026, 10, 12, 4, 25, tzinfo=timezone.utc)]
    entered, release = asyncio.Event(), asyncio.Event()
    adapter = AsyncMock()

    async def count_announcements(codes):
        """Menahan respons provider untuk menguji perubahan konfigurasi yang bersamaan."""
        entered.set()
        await release.wait()
        return announcement_batch(19, codes)

    async def change_category():
        """Mengubah kode kategori di bawah lock scope yang sama dengan handler."""
        async with db_pool.acquire() as connection:
            async with connection.transaction():
                await lock_arxiv_count_scope(connection, tenant, user)
                await connection.execute("UPDATE categories SET description='system:dynamic:cs.NEW' WHERE tenant_id=$1 AND user_id=$2", tenant, user)
                await sync_arxiv_count_schedule(connection, tenant, user, enqueue=enqueue_job, now_utc=current[0])

    adapter.count_announcements.side_effect = count_announcements
    service = handler(db_pool, adapter, current)
    running = asyncio.create_task(service.handle(counter_job(tenant, user, current[0]), job_context(current[0])))
    await entered.wait()
    mutation = asyncio.create_task(change_category())
    await asyncio.sleep(0.02)
    assert not mutation.done()
    release.set()
    assert await running == JobOutcome.SUCCEEDED
    await mutation
    assert await db_pool.fetchval("SELECT next_attempt_at FROM job_queue WHERE job_type='arxiv_daily_count' AND status='queued'") == current[0]
    adapter.count_announcements.side_effect = lambda codes: announcement_batch(23, codes)
    await service.handle(counter_job(tenant, user, current[0]), job_context(current[0]))
    assert await db_pool.fetchval("SELECT category_codes FROM arxiv_daily_counts") == ["cs.NEW"]
    assert await db_pool.fetchval("SELECT count FROM arxiv_daily_counts") == 23


@pytest.mark.asyncio
async def test_fractional_timezone_midnight_schedules_same_hour_new_day(db_pool):
    """Memastikan tengah malam zona pecahan UTC membuat job hari baru tanpa bentrok job berjalan."""
    tenant, user = await active_scope(db_pool, tz_name="Asia/Kathmandu")
    current = [datetime(2026, 10, 12, 18, 14, tzinfo=timezone.utc)]
    async with db_pool.acquire() as connection:
        await sync_arxiv_count_schedule(connection, tenant, user, enqueue=enqueue_job, now_utc=current[0])
        await connection.execute("UPDATE job_queue SET status='running' WHERE job_type='arxiv_daily_count'")
    adapter = AsyncMock()

    async def count_announcements(codes):
        """Mensimulasikan respons provider yang diterima sesudah tengah malam Kathmandu."""
        current[0] = datetime(2026, 10, 12, 18, 16, tzinfo=timezone.utc)
        return announcement_batch(11, codes)

    adapter.count_announcements.side_effect = count_announcements
    service = handler(db_pool, adapter, current)
    await service.handle(counter_job(tenant, user, current[0]), job_context(current[0]))
    queued = await db_pool.fetchrow("SELECT * FROM job_queue WHERE job_type='arxiv_daily_count' AND status='queued'")
    assert queued is not None and queued["next_attempt_at"] == current[0]
    assert "2026-10-13" in queued["idempotency_key"]
    await service.handle(counter_job(tenant, user, current[0]), job_context(current[0]))
    assert await db_pool.fetchval("SELECT count FROM arxiv_daily_counts WHERE local_date=$1", date(2026, 10, 13)) == 11


@pytest.mark.asyncio
async def test_same_user_two_tenants_schedule_and_count_independently(db_pool):
    """Memastikan unique antrean tidak menggabungkan job pengguna yang sama pada dua tenant."""
    tenant, user = await active_scope(db_pool)
    other_tenant = uuid4()
    await seed.seed_scope(db_pool, other_tenant, user)
    await seed.seed_settings(db_pool, other_tenant, user)
    category_id = uuid4()
    await db_pool.execute(
        "INSERT INTO categories (id,tenant_id,user_id,name,description) VALUES ($1,$2,$3,'Other tenant category','system:other:cs.LG')",
        category_id, other_tenant, user,
    )
    await db_pool.execute(
        "INSERT INTO topic_slots (id,tenant_id,user_id,category_id,rank,is_active) VALUES ($1,$2,$3,$4,2,true)",
        uuid4(), other_tenant, user, category_id,
    )
    current = [datetime(2026, 10, 12, 4, 25, tzinfo=timezone.utc)]
    async with db_pool.acquire() as connection:
        for scope in (tenant, other_tenant):
            await sync_arxiv_count_schedule(connection, scope, user, enqueue=enqueue_job, now_utc=current[0])
    assert await db_pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='arxiv_daily_count'") == 2
    adapter = AsyncMock()
    adapter.count_announcements.side_effect = lambda codes: announcement_batch(5, codes)
    service = handler(db_pool, adapter, current)
    for scope in (tenant, other_tenant):
        await service.handle(counter_job(scope, user, current[0]), job_context(current[0]))
    assert await db_pool.fetchval("SELECT count(*) FROM arxiv_daily_counts WHERE user_id=$1", user) == 2
    assert adapter.count_announcements.await_count == 2
