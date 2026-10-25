"""PostgreSQL proof that Library metadata and filters remain tenant scoped."""

import json
import os
from datetime import datetime, timezone
from uuid import uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest

from core_service.domain.report_pipeline_repository import AsyncpgReportPipelineRepository


@pytest.mark.asyncio
async def test_library_projection_returns_persisted_metadata_and_combined_filters():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await pool.execute(
            """DO $$ DECLARE row record; BEGIN
            FOR row IN (SELECT tablename FROM pg_tables WHERE schemaname='cortex' AND tablename <> 'alembic_version')
            LOOP EXECUTE 'TRUNCATE TABLE cortex.' || quote_ident(row.tablename) || ' CASCADE'; END LOOP;
            END $$"""
        )
        tenant, user, paper, report, job = (uuid4() for _ in range(5))
        now = datetime(2026, 8, 31, tzinfo=timezone.utc)
        await pool.execute(
            """INSERT INTO papers
            (id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,published_at,status)
            VALUES($1,$2,$3,'2608.12345','v1','Persisted title',$4::jsonb,'abstract',$5,'report_ready')""",
            paper, tenant, user, json.dumps(["Author One", "Author Two"]), now,
        )
        await pool.execute(
            """INSERT INTO job_queue
            (job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status,correlation_id)
            VALUES($1,$2,$3,'report_generation_v2','report:html_single_paper_v2:' || $4::text,'library-test-idempotency','2.0','succeeded',$5)""",
            job, tenant, user, str(paper), uuid4(),
        )
        await pool.execute(
            """INSERT INTO reports
            (id,tenant_id,user_id,paper_id,job_id,content_markdown,status,generated_at,pipeline_version)
            VALUES($1,$2,$3,$4,$5,'# Persisted title\n\nSummary.','report_ready',$6,'html_single_paper_v2')""",
            report, tenant, user, paper, job, now,
        )
        await pool.execute(
            """INSERT INTO report_pipeline_artifacts
            (id,report_id,tenant_id,user_id,job_id,run_id,pipeline_version,graph_version,source_hash,
             normalized_paper_json,content_plan_json,structure_plan_json,section_bodies_json,quality_result_json,
             provider_summary_json,signal_json,checkpoint_json,provenance_json,rendered_html,rendered_html_hash)
            VALUES($1,$2,$3,$4,$5,$6,'html_single_paper_v2','graph-v1','sha256:test',
             '{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,
             '<article>safe</article>',$7)""",
            uuid4(), report, tenant, user, job, uuid4(), "sha256:" + "a" * 64,
        )
        for dimension, code in (("category", "ml"), ("relevance", "retrieval"), ("contribution_type", "method")):
            await pool.execute(
                """INSERT INTO report_contribution_tags(id,tenant_id,user_id,report_id,dimension,tag_code)
                VALUES($1,$2,$3,$4,$5,$6)""",
                uuid4(), tenant, user, report, dimension, code,
            )
        await pool.execute(
            "INSERT INTO ratings(id,tenant_id,user_id,report_id,score) VALUES($1,$2,$3,$4,9)",
            uuid4(), tenant, user, report,
        )

        page = await AsyncpgReportPipelineRepository(pool).list_reports(
            tenant_id=str(tenant),
            user_id=str(user),
            cursor=None,
            page_size=25,
            category="ml",
            contribution_type="method",
            min_rating=8,
        )

        assert len(page.items) == 1
        item = page.items[0]
        assert item.title == "Persisted title"
        assert item.authors == ["Author One", "Author Two"]
        assert item.categories == ["ml"]
        assert item.relevance_tags == ["retrieval"]
        assert item.contribution_types == ["method"]
        assert item.rating == 9
    finally:
        await pool.close()


async def _seed_report(
    pool,
    tenant,
    user,
    *,
    title: str,
    markdown: str,
    generated_at: datetime,
    status: str = "report_ready",
    tags: tuple[tuple[str, str], ...] = (),
    rating: int | None = None,
) -> str:
    """Menyisipkan satu laporan lengkap dengan artefak, tag, dan rating opsional."""

    paper, job, report = uuid4(), uuid4(), uuid4()
    await pool.execute(
        """INSERT INTO papers
        (id,tenant_id,user_id,arxiv_id,source_revision,title,abstract_en,published_at,status)
        VALUES($1,$2,$3,$4,'v1',$5,'abstract',$6,'report_ready')""",
        paper, tenant, user, f"2608.{uuid4().int % 100000:05d}", title, generated_at,
    )
    await pool.execute(
        """INSERT INTO job_queue
        (job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status,correlation_id)
        VALUES($1,$2,$3,'report_generation_v2','report:html_single_paper_v2:' || $4::text,$5,'2.0','succeeded',$6)""",
        job, tenant, user, str(paper), f"library-filter-{report}", uuid4(),
    )
    await pool.execute(
        """INSERT INTO reports
        (id,tenant_id,user_id,paper_id,job_id,content_markdown,status,generated_at,pipeline_version)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8,'html_single_paper_v2')""",
        report, tenant, user, paper, job, markdown, status, generated_at,
    )
    await pool.execute(
        """INSERT INTO report_pipeline_artifacts
        (id,report_id,tenant_id,user_id,job_id,run_id,pipeline_version,graph_version,source_hash,
         normalized_paper_json,content_plan_json,structure_plan_json,section_bodies_json,quality_result_json,
         provider_summary_json,signal_json,checkpoint_json,provenance_json,rendered_html,rendered_html_hash)
        VALUES($1,$2,$3,$4,$5,$6,'html_single_paper_v2','graph-v1','sha256:test',
         '{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,
         '<article>safe</article>',$7)""",
        uuid4(), report, tenant, user, job, uuid4(), "sha256:" + "a" * 64,
    )
    for dimension, code in tags:
        await pool.execute(
            """INSERT INTO report_contribution_tags(id,tenant_id,user_id,report_id,dimension,tag_code)
            VALUES($1,$2,$3,$4,$5,$6)""",
            uuid4(), tenant, user, report, dimension, code,
        )
    if rating is not None:
        await pool.execute(
            "INSERT INTO ratings(id,tenant_id,user_id,report_id,score) VALUES($1,$2,$3,$4,$5)",
            uuid4(), tenant, user, report, rating,
        )
    return str(report)


@pytest.mark.asyncio
async def test_report_filters_match_production_sql_and_span_cursor_pages():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await pool.execute(
            """DO $$ DECLARE row record; BEGIN
            FOR row IN (SELECT tablename FROM pg_tables WHERE schemaname='cortex' AND tablename <> 'alembic_version')
            LOOP EXECUTE 'TRUNCATE TABLE cortex.' || quote_ident(row.tablename) || ' CASCADE'; END LOOP;
            END $$"""
        )
        tenant, user = uuid4(), uuid4()
        matching: set[str] = set()
        for index in range(5):
            matching.add(
                await _seed_report(
                    pool, tenant, user,
                    title=f"Retrieval report {index}",
                    markdown=f"# Retrieval report {index}\n\nContent without the hidden word.",
                    generated_at=datetime(2026, 5, index + 1, tzinfo=timezone.utc),
                    tags=(("category", "ml"), ("relevance", "retrieval"), ("contribution_type", "method")),
                    rating=8 + (index % 2),
                )
            )
        title_only = await _seed_report(
            pool, tenant, user,
            title="Unique needle heading",
            markdown="# Plain heading\n\nNo matching word here.",
            generated_at=datetime(2026, 5, 20, tzinfo=timezone.utc),
            tags=(("relevance", "survey"),),
        )
        failed = await _seed_report(
            pool, tenant, user,
            title="Failed report",
            markdown="# Failed report",
            generated_at=datetime(2026, 5, 21, tzinfo=timezone.utc),
            status="failed",
            tags=(("relevance", "retrieval"),),
        )

        repository = AsyncpgReportPipelineRepository(pool)
        keyword_page = await repository.list_reports(
            tenant_id=str(tenant), user_id=str(user), cursor=None, page_size=25,
            keyword="UNIQUE NEEDLE",
        )
        assert [str(item.id) for item in keyword_page.items] == [title_only]

        empty = await repository.list_reports(
            tenant_id=str(tenant), user_id=str(uuid4()), cursor=None, page_size=25,
        )
        missing = await repository.list_reports(
            tenant_id=str(tenant), user_id=str(user), cursor=None, page_size=25,
            keyword="no-matching-library-phrase",
        )
        assert empty.items == missing.items == []
        assert empty.next_cursor is missing.next_cursor is None

        tag_page = await repository.list_reports(
            tenant_id=str(tenant), user_id=str(user), cursor=None, page_size=25,
            relevance_tag="retrieval",
        )
        assert {str(item.id) for item in tag_page.items} == matching

        failed_page = await repository.list_reports(
            tenant_id=str(tenant), user_id=str(user), cursor=None, page_size=25,
            status="failed",
        )
        assert [str(item.id) for item in failed_page.items] == [failed]

        collected: list[str] = []
        cursor = None
        for _ in range(4):
            page = await repository.list_reports(
                tenant_id=str(tenant), user_id=str(user), cursor=cursor, page_size=2,
                relevance_tag="retrieval", category="ml", contribution_type="method",
                min_rating=8,
            )
            collected.extend(str(item.id) for item in page.items)
            cursor = page.next_cursor
            if cursor is None:
                break
        assert len(collected) == len(set(collected))
        assert set(collected) == matching

        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("SET LOCAL enable_seqscan = off")
                plan = await conn.fetch(
                    """EXPLAIN SELECT r.id FROM reports r
                    WHERE r.tenant_id=$1 AND r.user_id=$2 AND r.deleted_at IS NULL
                      AND r.status='report_ready'
                    ORDER BY r.generated_at DESC, r.id DESC LIMIT 25""",
                    tenant, user,
                )
                tag_plan = await conn.fetch(
                    """EXPLAIN SELECT ct.report_id FROM report_contribution_tags ct
                    WHERE ct.tenant_id=$1 AND ct.user_id=$2
                      AND ct.dimension='relevance' AND ct.tag_code='retrieval'""",
                    tenant, user,
                )
        assert any("idx_reports_scope_generated" in row[0] for row in plan)
        assert any("idx_report_contribution_tags_dimension" in row[0] for row in tag_plan)
    finally:
        await pool.close()
