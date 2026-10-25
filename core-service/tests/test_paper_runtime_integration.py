"""PostgreSQL integration coverage for the durable paper/daily adapter."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta, timezone
from uuid import UUID, uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest
import pytest_asyncio

from core_service.domain.paper_repository import PaperConflictError, get_paper_read_repo
from core_service.infrastructure.paper_runtime import AsyncpgPaperRepository
from core_service.infrastructure.supabase_runtime import (
    configure_core_runtime_from_environment,
    reset_core_runtime,
)


@pytest_asyncio.fixture
async def database_pool() -> AsyncIterator[asyncpg.Pool]:
    """Use a migrated PostgreSQL instance; no in-memory persistence is involved."""
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], min_size=1, max_size=4,
        server_settings=TEST_DATABASE_SERVER_SETTINGS,
    )
    try:
        await pool.execute(
            "TRUNCATE TABLE exclusions, daily_list_items, daily_lists, papers RESTART IDENTITY CASCADE"
        )
        yield pool
    finally:
        await pool.close()


async def _save(
    repo: AsyncpgPaperRepository,
    *,
    tenant_id: str,
    user_id: str,
    status: str = "pending_triage",
    published_at: datetime | None = None,
    arxiv_id: str | None = None,
) -> str:
    paper_id = str(uuid4())
    await repo.save_canonical_paper(
        paper_id=paper_id,
        tenant_id=tenant_id,
        user_id=user_id,
        arxiv_id=arxiv_id or f"2608.{uuid4().int % 100000:05d}",
        source_revision="v1",
        title="Persistent paper",
        authors=["Author"],
        abstract_en="Safe integration fixture.",
        published_at=published_at or datetime.now(timezone.utc),
        status=status,
    )
    return paper_id


@pytest.mark.asyncio
async def test_paper_adapter_persists_revisions_scopes_tenants_and_rejects_duplicate(
    database_pool: asyncpg.Pool,
) -> None:
    repo = AsyncpgPaperRepository(database_pool)
    tenant_id, user_id = str(uuid4()), str(uuid4())
    paper_id = await _save(repo, tenant_id=tenant_id, user_id=user_id, arxiv_id="2608.00001")

    restarted_repository = AsyncpgPaperRepository(database_pool)
    assert await restarted_repository.get_paper(tenant_id, user_id, paper_id) is not None
    assert await restarted_repository.get_paper(str(uuid4()), str(uuid4()), paper_id) is None

    with pytest.raises(PaperConflictError):
        await _save(
            repo, tenant_id=tenant_id, user_id=user_id, arxiv_id="2608.00001"
        )


@pytest.mark.asyncio
async def test_production_composition_binds_asyncpg_paper_daily_adapter(
    database_pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "papers")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
    monkeypatch.setenv("DATABASE_URL", os.environ["DATABASE_URL"])
    monkeypatch.setenv("SUPABASE_JWT_SECRET", str(uuid4()))
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    reset_core_runtime()

    pool = await configure_core_runtime_from_environment()
    try:
        assert isinstance(get_paper_read_repo(), AsyncpgPaperRepository)
    finally:
        if pool is not None:
            await pool.close()
        reset_core_runtime()


@pytest.mark.asyncio
async def test_daily_list_is_idempotent_and_contains_only_its_scoped_papers(
    database_pool: asyncpg.Pool,
) -> None:
    repo = AsyncpgPaperRepository(database_pool)
    tenant_id, user_id = str(uuid4()), str(uuid4())
    other_tenant, other_user = str(uuid4()), str(uuid4())
    paper_id = await _save(repo, tenant_id=tenant_id, user_id=user_id)
    daily_ids = await asyncio.gather(
        repo.create_daily_list(tenant_id, user_id, date(2026, 8, 30)),
        repo.create_daily_list(tenant_id, user_id, date(2026, 8, 30)),
    )
    assert daily_ids[0] == daily_ids[1]
    await repo.add_daily_list_item(
        daily_list_id=daily_ids[0], tenant_id=tenant_id, user_id=user_id, paper_id=paper_id, rank=1
    )
    await database_pool.execute(
        "UPDATE daily_list_items SET triage_state='offered' WHERE daily_list_id=$1 AND paper_id=$2",
        daily_ids[0], paper_id,
    )

    daily = await AsyncpgPaperRepository(database_pool).get_daily_list(
        tenant_id, user_id, date(2026, 8, 30)
    )
    assert daily is not None and [paper.id for paper in daily.items] == [paper_id]
    assert daily.items[0].triage_state == "offered"
    assert await repo.get_daily_list(other_tenant, other_user, date(2026, 8, 30)) is None


@pytest.mark.asyncio
async def test_pending_rejected_and_cursor_reads_are_stable_and_indexed(
    database_pool: asyncpg.Pool,
) -> None:
    repo = AsyncpgPaperRepository(database_pool)
    tenant_id, user_id = str(uuid4()), str(uuid4())
    now = datetime.now(timezone.utc)
    first = await _save(repo, tenant_id=tenant_id, user_id=user_id, status="deferred", published_at=now)
    second = await _save(repo, tenant_id=tenant_id, user_id=user_id, status="deferred", published_at=now)
    rejected_recent = await _save(repo, tenant_id=tenant_id, user_id=user_id, status="rejected", published_at=now)
    rejected_old = await _save(repo, tenant_id=tenant_id, user_id=user_id, status="rejected", published_at=now)
    await database_pool.execute("UPDATE papers SET updated_at = $2 WHERE id = $1", first, now - timedelta(minutes=3))
    await database_pool.execute("UPDATE papers SET updated_at = $2 WHERE id = $1", second, now - timedelta(minutes=2))
    await database_pool.execute("UPDATE papers SET updated_at = $2 WHERE id = $1", rejected_recent, now - timedelta(minutes=1))
    await database_pool.execute("UPDATE papers SET updated_at = $2 WHERE id = $1", rejected_old, now - timedelta(days=8))

    pending = await repo.get_pending_papers(tenant_id, user_id, None, 10)
    assert {paper.id for paper in pending.items} == {first, second}
    assert all(paper.triage_state is None for paper in pending.items)
    recent_rejected = await repo.get_recent_rejected_papers(tenant_id, user_id, None, 10)
    assert [paper.id for paper in recent_rejected.items] == [rejected_recent]
    assert recent_rejected.items[0].triage_state is None

    page_one = await repo.list_papers(tenant_id, user_id, None, 1)
    assert page_one.next_cursor is not None
    newest = await _save(repo, tenant_id=tenant_id, user_id=user_id, published_at=now)
    page_two = await repo.list_papers(tenant_id, user_id, page_one.next_cursor, 10)
    assert newest not in {paper.id for paper in page_two.items}
    assert {paper.id for paper in page_two.items}.issuperset({first, second, rejected_old})

    indexes = await database_pool.fetch(
        "SELECT indexname FROM pg_indexes WHERE tablename IN ('papers', 'daily_lists', 'daily_list_items', 'exclusions')"
    )
    names = {row["indexname"] for row in indexes}
    assert {
        "idx_papers_scope_updated",
        "idx_daily_lists_scope_date",
        "idx_daily_list_items_scope_rank",
        "idx_exclusions_scope_paper",
    }.issubset(names)


@pytest.mark.asyncio
async def test_latest_projection_reuses_one_job_across_page_detail_and_daily(database_pool):
    """Format berbeda dan timestamp sama memilih job deterministik serta alasan aman."""
    from core_service.infrastructure.paper_report_projection import REPORT_COLUMNS, REPORT_JOINS

    repo = AsyncpgPaperRepository(database_pool)
    tenant, user = str(uuid4()), str(uuid4())
    paper = await _save(repo, tenant_id=tenant, user_id=user, status="report_failed")
    timestamp = datetime.now(timezone.utc)
    jobs = sorted([uuid4(), uuid4()])
    for job, version, reason in zip(jobs, ["html_single_paper_v2", "prose_summary_v1"], ["PROVIDER_TIMEOUT", "private provider payload"]):
        await database_pool.execute(
            """INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status,error_reason,created_at,next_attempt_at,correlation_id)
            VALUES($1,$2,$3,'report_generation_v2',$4,$5,'2.0','failed',$6,$7,$7,$8)""",
            job, UUID(tenant), UUID(user), f"report:{version}:{paper}", str(job), reason, timestamp, uuid4(),
        )
    # Job milik scope lain dan tipe lain tidak boleh menggantikan proyeksi laporan.
    for owner, job_type in [(uuid4(), "report_generation_v2"), (UUID(user), "daily_fetch")]:
        await database_pool.execute(
            """INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status,created_at,correlation_id)
            VALUES($1,$2,$3,$4,$5,$6,'2.0','queued',$7,$8)""",
            uuid4(), UUID(tenant), owner, job_type, f"report:prose_summary_v1:{paper}", str(uuid4()), timestamp+timedelta(days=1), uuid4(),
        )
    reports = sorted([uuid4(), uuid4()])
    for report, job, version in zip(reports, jobs, ["html_single_paper_v2", "prose_summary_v1"]):
        await database_pool.execute(
            """INSERT INTO reports(id,tenant_id,user_id,paper_id,job_id,content_markdown,status,generated_at,pipeline_version)
            VALUES($1,$2,$3,$4,$5,'# Report','report_ready',$6,$7)""",
            report, UUID(tenant), UUID(user), UUID(paper), job, timestamp, version,
        )
    await database_pool.execute("UPDATE reports SET deleted_at=now() WHERE id=$1", reports[-1])
    daily_id = await repo.create_daily_list(tenant, user, date(2026, 10, 24))
    await repo.add_daily_list_item(daily_list_id=daily_id, tenant_id=tenant, user_id=user, paper_id=paper, rank=1)
    page = await repo.list_papers(tenant, user, None, 25)
    detail = await repo.get_paper(tenant, user, paper)
    daily = await repo.get_daily_list(tenant, user, date(2026, 10, 24))
    for item in [page.items[0], detail, daily.items[0]]:
        assert item.active_job_id == str(jobs[-1])
        assert item.pipeline_version == "prose_summary_v1"
        assert item.job_status == "failed" and item.failure_code == "UNKNOWN_FAILURE"
        assert item.next_attempt_at == timestamp and item.report_id == str(reports[0])
        assert "private provider" not in item.model_dump_json()
    plan = await database_pool.fetch(
        f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT p.id,{REPORT_COLUMNS} FROM papers p {REPORT_JOINS} WHERE p.tenant_id=$1 AND p.user_id=$2 ORDER BY p.updated_at DESC,p.id DESC LIMIT 25",
        UUID(tenant), UUID(user),
    )
    print("PAPER_PROJECTION_EXPLAIN", plan[0][0])
    assert "Nested Loop" in str(plan)
