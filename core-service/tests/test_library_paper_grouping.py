"""Verifikasi proyeksi satu paper sebelum cursor melalui PostgreSQL sebenarnya."""

import os
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import asyncpg
import pytest

from contracts.arxiv_catalog import ARXIV_TAXONOMY
from core_service.domain.report_pipeline_repository import AsyncpgReportPipelineRepository
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
from tests.test_library_projection_integration import _seed_report


@pytest.mark.asyncio
async def test_paper_grouping_precedes_pagination_and_preserves_filters_and_scope():
    """Beberapa format tidak menggandakan paper, urutan, kategori, atau halaman."""
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        tenant, user = uuid4(), uuid4()
        now = datetime(2026, 10, 29, tzinfo=timezone.utc)
        pairs = []
        for index in range(3):
            source = await _seed_report(
                pool, tenant, user, title=f"Paper {index}", markdown="# Source",
                generated_at=now + timedelta(hours=index),
                tags=(("category", "cs.SE"),), rating=10 - index,
            )
            summary = await _seed_report(
                pool, tenant, user, title=f"Temporary {index}", markdown="# Summary",
                generated_at=now + timedelta(hours=index + 10), rating=index + 1,
            )
            paper = await pool.fetchval("SELECT paper_id FROM reports WHERE id=$1", UUID(source))
            await pool.execute(
                "UPDATE reports SET paper_id=$1,pipeline_version='prose_summary_v1' WHERE id=$2",
                paper, UUID(summary),
            )
            await pool.execute(
                "UPDATE report_pipeline_artifacts SET pipeline_version='prose_summary_v1' WHERE report_id=$1",
                UUID(summary),
            )
            pairs.append((source, summary, paper))
        await _seed_report(
            pool, tenant, uuid4(), title="Other user", markdown="# Private",
            generated_at=now, tags=(("category", "cs.SE"),),
        )
        repo = AsyncpgReportPipelineRepository(pool)
        base = dict(tenant_id=str(tenant), user_id=str(user), page_size=1, group_by_paper=True)
        for sort, expected in (
            ("newest", list(reversed(pairs))), ("oldest", pairs), ("highest_rated", pairs)
        ):
            items, cursor = [], None
            for _ in range(4):
                page = await repo.list_reports(**base, cursor=cursor, sort=sort, category="Computer Science")
                items.extend(page.items)
                cursor = page.next_cursor
                if cursor is None:
                    break
            assert [str(item.id) for item in items] == [pair[1] for pair in expected]
            assert len({item.paper_id for item in items}) == 3
            assert cursor is None
        filtered = await repo.list_reports(
            **{**base, "page_size": 25}, cursor=None,
            category="Computer Science", pipeline_version="prose_summary_v1",
        )
        assert {str(item.id) for item in filtered.items} == {pair[1] for pair in pairs}
        assert all(item.pipeline_version == "prose_summary_v1" for item in filtered.items)
        missing = await repo.list_reports(**base, cursor=None, category="Economics")
        assert missing.items == []
        # Metadata akuisisi tetap menjadi bukti kategori ketika format baru tidak memiliki tag.
        await pool.execute("DELETE FROM report_contribution_tags WHERE tenant_id=$1 AND user_id=$2", tenant, user)
        category_id, slot_id, daily_id, session_id = (uuid4() for _ in range(4))
        await pool.execute(
            "INSERT INTO categories(id,tenant_id,user_id,name) VALUES($1,$2,$3,'Software Engineering')",
            category_id, tenant, user,
        )
        await pool.execute(
            "INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank) VALUES($1,$2,$3,$4,1)",
            slot_id, tenant, user, category_id,
        )
        await pool.execute(
            "INSERT INTO daily_lists(id,tenant_id,user_id,local_date,status) VALUES($1,$2,$3,$4,'active')",
            daily_id, tenant, user, now.date(),
        )
        await pool.execute(
            "INSERT INTO daily_list_items(id,tenant_id,user_id,daily_list_id,paper_id,topic_slot_id) VALUES($1,$2,$3,$4,$5,$6)",
            uuid4(), tenant, user, daily_id, pairs[0][2], slot_id,
        )
        await pool.execute(
            """INSERT INTO custom_search_sessions(id,tenant_id,user_id,category_key,category_name,max_results,status)
            VALUES($1,$2,$3,'cs-se','Software Engineering',1,'completed')""", session_id, tenant, user,
        )
        await pool.execute(
            """INSERT INTO custom_search_candidates(id,session_id,tenant_id,user_id,arxiv_id,source_revision,
            title,authors,abstract_en,published_at,source_url,search_rank)
            SELECT $1,$2,tenant_id,user_id,arxiv_id,source_revision,title,'[]'::jsonb,abstract_en,published_at,
            'https://arxiv.org/abs/' || arxiv_id,1 FROM papers WHERE id=$3""",
            uuid4(), session_id, pairs[1][2],
        )
        acquired = await repo.list_reports(**{**base, "page_size": 25}, cursor=None, category="Computer Science")
        assert {item.paper_id for item in acquired.items} == {pairs[0][2], pairs[1][2]}
        await pool.execute("UPDATE custom_search_sessions SET user_id=$1 WHERE id=$2", uuid4(), session_id)
        isolated = await repo.list_reports(**{**base, "page_size": 25}, cursor=None, category="Computer Science")
        assert [item.paper_id for item in isolated.items] == [pairs[0][2]]
        formats = await repo.list_paper_formats(tenant_id=str(tenant), user_id=str(user), paper_id=pairs[0][2])
        assert {item.pipeline_version for item in formats.items} == {"html_single_paper_v2", "prose_summary_v1"}
        facets = await repo.list_facets(tenant_id=str(tenant), user_id=str(user))
        assert facets.categories == [group.name for group in ARXIV_TAXONOMY]
        legacy = await repo.list_reports(**{**base, "page_size": 25, "group_by_paper": False}, cursor=None)
        assert len(legacy.items) == 6
    finally:
        await pool.close()
