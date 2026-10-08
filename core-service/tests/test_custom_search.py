import asyncio
import os
from datetime import datetime, timezone
from uuid import UUID, uuid4
import asyncpg
import pytest

from core_service.infrastructure.custom_search_runtime import (
    AsyncpgCustomSearchRepository,
    CustomSearchService,
    InvalidCategoryError,
)
from core_service.infrastructure.manual_arxiv_runtime import ArxivMetadata


NOW = datetime(2026, 9, 8, tzinfo=timezone.utc)


class MockCustomSearchAdapter:
    def __init__(self, candidates: list[ArxivMetadata], html_avail: dict[str, bool]):
        self._candidates = candidates
        self._html_avail = html_avail

    async def search_by_category(self, category: str, max_results: int = 30) -> list[ArxivMetadata]:
        return self._candidates[:max_results]

    async def check_html_availability(self, identifier: str, revision: str | None = None) -> tuple[bool, str | None]:
        has_html = self._html_avail.get(identifier, True)
        return has_html, ("native_arxiv_html" if has_html else None)


async def clean(pool):
    await pool.execute("""
        DO $$ DECLARE r record;
        BEGIN
            FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version') LOOP
                EXECUTE 'TRUNCATE TABLE public.'||quote_ident(r.tablename)||' CASCADE';
            END LOOP;
        END $$
    """)


@pytest.mark.asyncio
async def test_custom_search_end_to_end():
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"])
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
