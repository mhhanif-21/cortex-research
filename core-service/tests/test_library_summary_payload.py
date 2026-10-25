"""Pembuktian payload Library ringkas dengan pencarian isi dan reader tetap utuh."""

import os
from datetime import datetime, timezone
from uuid import uuid4

import asyncpg
import pytest

from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
from tests.test_library_projection_integration import _seed_report
from core_service.domain.report_pipeline_repository import AsyncpgReportPipelineRepository


@pytest.mark.asyncio
async def test_library_summary_omits_artifact_but_keeps_content_search_and_reader():
    """Isi panjang tidak ikut daftar; pencarian isi dan endpoint artefak masih lengkap."""
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        tenant, user = uuid4(), uuid4()
        markdown = "# Report title\n\n" + "Evidence from the paper. " * 5000 + "deep-search-token"
        report = await _seed_report(pool, tenant, user, title="Paper title", markdown=markdown, generated_at=datetime.now(timezone.utc), rating=8, tags=(("category", "cs.ai"),))
        repo = AsyncpgReportPipelineRepository(pool)
        page = await repo.list_reports(tenant_id=str(tenant), user_id=str(user), cursor=None, page_size=25, keyword="deep-search-token")
        item = page.items[0].model_dump(mode="json")
        assert "content_markdown" not in item and "html_content" not in item
        assert len(item["summary"]) <= 240 and item["summary"].startswith("Evidence")
        assert item["rating"] == 8 and item["categories"] == ["cs.ai"]
        assert len(page.model_dump_json()) < len(markdown) // 20
        artifact = await repo.get_report(tenant_id=str(tenant), user_id=str(user), report_id=report)
        assert artifact.markdown_content == markdown and artifact.html_content == "<article>safe</article>"
    finally:
        await pool.close()
