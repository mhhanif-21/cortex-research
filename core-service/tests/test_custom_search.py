import asyncio
import os
from datetime import datetime, timezone
from uuid import UUID, uuid4
import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest

from core_service.infrastructure.custom_search_runtime import (
    AsyncpgCustomSearchRepository,
    CustomSearchService,
    InvalidCategoryError,
)
from core_service.infrastructure.custom_search_errors import CustomSearchQuotaError, NoResultsError
from core_service.infrastructure.custom_search_repository import (
    _configured_custom_search_daily_quota,
)
from core_service.infrastructure.manual_arxiv_runtime import ArxivMetadata


NOW = datetime(2026, 9, 8, tzinfo=timezone.utc)


class MockCustomSearchAdapter:
    def __init__(
        self,
        candidates: list[ArxivMetadata],
        html_avail: dict[str, bool],
        by_category: dict[str, list[ArxivMetadata]] | None = None,
    ):
        self._candidates = candidates
        self._html_avail = html_avail
        self._by_category = by_category or {}

    async def search_by_category(self, category: str, max_results: int = 30) -> list[ArxivMetadata]:
        candidates = self._by_category.get(category, self._candidates)
        return candidates[:max_results]

    async def check_html_availability(self, identifier: str, revision: str | None = None) -> tuple[bool, str | None]:
        has_html = self._html_avail.get(identifier, True)
        return has_html, ("native_arxiv_html" if has_html else None)


async def clean(pool):
    await pool.execute("""
        DO $$ DECLARE r record;
        BEGIN
            FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname='cortex' AND tablename <> 'alembic_version') LOOP
                EXECUTE 'TRUNCATE TABLE cortex.'||quote_ident(r.tablename)||' CASCADE';
            END LOOP;
        END $$
    """)


@pytest.mark.asyncio
async def test_custom_search_end_to_end():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await clean(pool)
        tenant_id = str(uuid4())
        user_id = str(uuid4())
        await pool.execute(
            "INSERT INTO user_settings (id,tenant_id,user_id,timezone,fetch_time,notification_time,reminder_time,generation_config,personalization_config) VALUES ($1,$2,$3,'Asia/Jakarta','08:00','09:00','10:00','{\"default_pipeline_version\": \"aspect_matrix_v1\"}'::jsonb,'{}'::jsonb)",
            uuid4(), UUID(tenant_id), UUID(user_id),
        )

        # Setup 3 candidate papers:
        # Paper 1: has HTML
        # Paper 2: NO HTML
        # Paper 3: has HTML
        candidates = [
            ArxivMetadata("2609.00001", "v1", "Paper One", "Abstract one", ["Author A"], NOW, False),
            ArxivMetadata("2609.00002", "v1", "Paper Two (No HTML)", "Abstract two", ["Author B"], NOW, False),
            ArxivMetadata("2609.00003", "v1", "Paper Three", "Abstract three", ["Author C"], NOW, False),
        ]
        html_avail = {
            "2609.00001": True,
            "2609.00002": False,
            "2609.00003": True,
        }
        adapter = MockCustomSearchAdapter(candidates, html_avail)
        repo = AsyncpgCustomSearchRepository(pool)
        service = CustomSearchService(repo, adapter)

        # 1. Test invalid category
        with pytest.raises(InvalidCategoryError):
            await service.search(tenant_id=tenant_id, user_id=user_id, category_key="invalid-cat", max_results=10)

        # 2. Test search: should return 2 candidates (Paper 1 and Paper 3). Paper 2 filtered out due to no HTML.
        resp = await service.search(tenant_id=tenant_id, user_id=user_id, category_key="ai", max_results=10)
        assert resp.category_key == "ai"
        assert resp.category_name == "Artificial Intelligence"
        assert len(resp.candidates) == 2
        assert resp.candidates[0].arxiv_id == "2609.00001"
        assert resp.candidates[1].arxiv_id == "2609.00003"
        assert resp.total_found == 3
        assert resp.total_excluded == 0
        assert resp.total_no_html == 1

        # 3. User selects Paper 1 to generate, skips Paper 3
        selected_id = resp.candidates[0].candidate_id
        session_id = resp.session_id

        gen_resp = await service.generate(
            tenant_id=tenant_id,
            user_id=user_id,
            session_id=session_id,
            selected_candidate_ids=[selected_id],
            pipeline_version=None,
            correlation_id=uuid4(),
            idempotency_key="test_custom_gen_1",
        )
        assert gen_resp.generated_count == 1
        assert gen_resp.skipped_count == 1
        assert len(gen_resp.generated_papers) == 1

        # Verify DB records
        # Paper 1 in job_queue with status queued, memakai format default pengaturan
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'") == 1
        business_key = await pool.fetchval(
            "SELECT business_key FROM job_queue WHERE job_type='report_generation_v2'"
        )
        assert business_key.startswith("report:aspect_matrix_v1:")
        # Paper 3 in exclusions with reason custom_search_skipped
        assert await pool.fetchval("SELECT count(*) FROM exclusions WHERE reason='custom_search_skipped'") == 1

        # 4. Search again: both Paper 1 (in papers) and Paper 3 (in custom_search_candidates & exclusions) are excluded!
        resp2 = await service.search(tenant_id=tenant_id, user_id=user_id, category_key="ai", max_results=10)
        assert len(resp2.candidates) == 0
        assert resp2.total_excluded == 2
        assert resp2.total_no_html == 1
    finally:
        await pool.close()


def _metadata(identifier: str, title: str) -> ArxivMetadata:
    return ArxivMetadata(identifier, "v1", title, f"Abstract {identifier}", ["Author"], NOW, False)


@pytest.mark.asyncio
async def test_custom_search_multi_category_merges_dedupes_and_orders_stably():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await clean(pool)
        tenant_id, user_id = str(uuid4()), str(uuid4())
        shared = _metadata("2609.20002", "Shared across categories")
        by_category = {
            "cs.AI": [_metadata("2609.20001", "AI one"), shared],
            "cs.LG": [shared, _metadata("2609.20003", "ML one")],
        }
        adapter = MockCustomSearchAdapter([], {}, by_category=by_category)
        service = CustomSearchService(AsyncpgCustomSearchRepository(pool), adapter)

        resp = await service.search(
            tenant_id=tenant_id, user_id=user_id,
            category_key="ai, machine-learning", max_results=10,
        )

        assert resp.category_key == "ai, machine-learning"
        assert resp.category_name == "Artificial Intelligence, Machine Learning"
        assert [category.category_key for category in resp.categories] == ["ai", "machine-learning"]
        assert [c.arxiv_id for c in resp.candidates] == ["2609.20001", "2609.20002", "2609.20003"]
        assert [c.search_rank for c in resp.candidates] == [1, 2, 3]
        assert resp.total_found == 3
        assert resp.total_excluded == 0
        assert resp.total_no_html == 0

        session = await pool.fetchrow(
            "SELECT category_key, category_name, status FROM custom_search_sessions WHERE id=$1",
            resp.session_id,
        )
        assert session["category_key"] == "ai, machine-learning"
        assert session["category_name"] == "Artificial Intelligence, Machine Learning"
        assert session["status"] == "active"
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_custom_search_rejects_invalid_segment_in_multi_category():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await clean(pool)
        tenant_id, user_id = str(uuid4()), str(uuid4())
        service = CustomSearchService(AsyncpgCustomSearchRepository(pool), MockCustomSearchAdapter([], {}))
        with pytest.raises(InvalidCategoryError):
            await service.search(tenant_id=tenant_id, user_id=user_id, category_key="ai,unknown-cat", max_results=5)
        with pytest.raises(InvalidCategoryError):
            await service.search(tenant_id=tenant_id, user_id=user_id, category_key="ai,,nlp", max_results=5)
        assert await pool.fetchval("SELECT count(*) FROM custom_search_sessions") == 0
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_custom_search_persists_empty_session_and_raises_no_results():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await clean(pool)
        tenant_id, user_id = str(uuid4()), str(uuid4())
        no_html = _metadata("2609.30001", "No HTML")
        adapter = MockCustomSearchAdapter([no_html], {"2609.30001": False})
        service = CustomSearchService(AsyncpgCustomSearchRepository(pool), adapter)

        resp = await service.search(tenant_id=tenant_id, user_id=user_id, category_key="ai", max_results=5)
        assert resp.candidates == []
        assert resp.total_found == 1
        assert resp.total_no_html == 1

        session = await pool.fetchrow("SELECT status FROM custom_search_sessions WHERE id=$1", resp.session_id)
        assert session is not None and session["status"] == "active"
        assert await pool.fetchval(
            "SELECT count(*) FROM custom_search_candidates WHERE session_id=$1", resp.session_id
        ) == 0

        with pytest.raises(NoResultsError):
            await service.generate(
                tenant_id=tenant_id, user_id=user_id, session_id=resp.session_id,
                selected_candidate_ids=[uuid4()], pipeline_version=None,
                correlation_id=uuid4(), idempotency_key="empty-session-key",
            )
        assert await pool.fetchval("SELECT count(*) FROM job_queue") == 0
        assert await pool.fetchval("SELECT count(*) FROM quota_usage_log") == 0
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_custom_search_quota_rejects_whole_request_before_writes(monkeypatch):
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await clean(pool)
        monkeypatch.setenv("CUSTOM_SEARCH_REPORT_DAILY_QUOTA", "1")
        tenant_id, user_id = str(uuid4()), str(uuid4())
        candidates = [_metadata("2609.40001", "One"), _metadata("2609.40002", "Two")]
        adapter = MockCustomSearchAdapter(candidates, {})
        service = CustomSearchService(AsyncpgCustomSearchRepository(pool), adapter)

        resp = await service.search(tenant_id=tenant_id, user_id=user_id, category_key="ai", max_results=2)
        assert len(resp.candidates) == 2

        with pytest.raises(CustomSearchQuotaError):
            await service.generate(
                tenant_id=tenant_id, user_id=user_id, session_id=resp.session_id,
                selected_candidate_ids=[c.candidate_id for c in resp.candidates],
                pipeline_version=None, correlation_id=uuid4(), idempotency_key="quota-block-key",
            )
        assert await pool.fetchval("SELECT count(*) FROM job_queue") == 0
        assert await pool.fetchval("SELECT count(*) FROM quota_usage_log") == 0
        assert await pool.fetchval("SELECT count(*) FROM papers") == 0
        assert await pool.fetchval(
            "SELECT status FROM custom_search_sessions WHERE id=$1", resp.session_id
        ) == "active"

        allowed = await service.generate(
            tenant_id=tenant_id, user_id=user_id, session_id=resp.session_id,
            selected_candidate_ids=[resp.candidates[0].candidate_id],
            pipeline_version=None, correlation_id=uuid4(), idempotency_key="quota-fit-key",
        )
        assert allowed.generated_count == 1
        quota_units = await pool.fetchval(
            "SELECT COALESCE(sum(units),0) FROM quota_usage_log"
            " WHERE capability='custom-search-report-generation'"
        )
        assert quota_units == 1
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_custom_search_marks_stale_sessions_expired():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await clean(pool)
        tenant_id, user_id = str(uuid4()), str(uuid4())
        tenant_uuid, user_uuid = UUID(tenant_id), UUID(user_id)
        stale_id = uuid4()
        await pool.execute(
            """INSERT INTO custom_search_sessions
               (id, tenant_id, user_id, category_key, category_name, max_results, status, created_at, updated_at)
               VALUES ($1,$2,$3,'ai','Artificial Intelligence',5,'active',
                       now() - interval '25 hours', now() - interval '25 hours')""",
            stale_id, tenant_uuid, user_uuid,
        )
        service = CustomSearchService(AsyncpgCustomSearchRepository(pool), MockCustomSearchAdapter([], {}))
        await service.search(tenant_id=tenant_id, user_id=user_id, category_key="ai", max_results=5)
        assert await pool.fetchval(
            "SELECT status FROM custom_search_sessions WHERE id=$1", stale_id
        ) == "expired"
    finally:
        await pool.close()


def test_configured_custom_search_daily_quota_environment(monkeypatch):
    monkeypatch.delenv("CUSTOM_SEARCH_REPORT_DAILY_QUOTA", raising=False)
    assert _configured_custom_search_daily_quota() == 50
    monkeypatch.setenv("CUSTOM_SEARCH_REPORT_DAILY_QUOTA", "7")
    assert _configured_custom_search_daily_quota() == 7
    monkeypatch.setenv("CUSTOM_SEARCH_REPORT_DAILY_QUOTA", "not-a-number")
    with pytest.raises(ValueError):
        _configured_custom_search_daily_quota()
    monkeypatch.setenv("CUSTOM_SEARCH_REPORT_DAILY_QUOTA", "0")
    with pytest.raises(ValueError):
        _configured_custom_search_daily_quota()
