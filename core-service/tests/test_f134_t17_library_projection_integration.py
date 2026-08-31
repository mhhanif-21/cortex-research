"""PostgreSQL proof that Library metadata and filters remain tenant scoped."""

import json
import os
from datetime import datetime, timezone
from uuid import uuid4

import asyncpg
import pytest

from core_service.domain.report_pipeline_repository import AsyncpgReportPipelineRepository


@pytest.mark.asyncio
async def test_library_projection_returns_persisted_metadata_and_combined_filters():
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"])
    try:
        await pool.execute(
            """DO $$ DECLARE row record; BEGIN
            FOR row IN (SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version')
            LOOP EXECUTE 'TRUNCATE TABLE public.' || quote_ident(row.tablename) || ' CASCADE'; END LOOP;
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
