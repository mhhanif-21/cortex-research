"""PostgreSQL integration coverage for the Core v2 report submission boundary."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import uuid4

import asyncpg
import pytest

from core_service.domain.report_pipeline_repository import (
    AsyncpgReportPipelineRepository,
    V2_REPORT_JOB_TYPE,
    report_business_key,
)


@pytest.mark.asyncio
async def test_v2_submission_is_version_scoped_idempotent_and_pollable(empty_db):
    del empty_db
    tenant_id, user_id, paper_id, correlation_id = (uuid4() for _ in range(4))
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings={"search_path": "cortex,pg_catalog,public"})
    try:
        async with pool.acquire() as conn:
            now = datetime.now(timezone.utc)
            await conn.execute(
                """
                INSERT INTO papers
                    (id, tenant_id, user_id, arxiv_id, source_revision, title,
                     abstract_en, status, created_at, updated_at, version)
                VALUES ($1, $2, $3, '2401.12345', 'v1', 'Test Paper',
                        'English abstract', 'accepted', $4, $4, 1)
                """,
                paper_id, tenant_id, user_id, now,
            )
        repository = AsyncpgReportPipelineRepository(pool)
        first = await repository.submit(
            tenant_id=str(tenant_id), user_id=str(user_id), paper_id=paper_id,
            pipeline_version="html_single_paper_v2", idempotency_key="report-submit-key-0001",
            correlation_id=correlation_id,
        )
        repeated = await repository.submit(
            tenant_id=str(tenant_id), user_id=str(user_id), paper_id=paper_id,
            pipeline_version="html_single_paper_v2", idempotency_key="report-submit-key-0001",
            correlation_id=correlation_id,
        )
        status = await repository.get_status(
            tenant_id=str(tenant_id), user_id=str(user_id), report_id=first.job_id
        )

        assert repeated.job_id == first.job_id
        assert status.status == "queued"
        assert status.paper_id == paper_id
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT job_type, business_key, contract_version FROM job_queue WHERE job_id = $1",
                first.job_id,
            )
            paper = await conn.fetchrow("SELECT status, version FROM papers WHERE id = $1", paper_id)
        assert row["job_type"] == V2_REPORT_JOB_TYPE
        assert row["business_key"] == report_business_key("html_single_paper_v2", paper_id)
        assert row["contract_version"] == "2.0"
        assert paper["status"] == "processing"
        assert paper["version"] == 2

        reused = await repository.submit(
            tenant_id=str(tenant_id), user_id=str(user_id), paper_id=paper_id,
            pipeline_version="html_single_paper_v2", idempotency_key="report-submit-key-0002",
            correlation_id=correlation_id,
        )
        assert reused.job_id == first.job_id
        async with pool.acquire() as conn:
            job_count = await conn.fetchval(
                "SELECT count(*) FROM job_queue WHERE job_type = $1", V2_REPORT_JOB_TYPE
            )
        assert job_count == 1
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_format_submission_is_allowed_after_a_committed_report(empty_db):
    del empty_db
    tenant_id, user_id, paper_id, correlation_id = (uuid4() for _ in range(4))
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings={"search_path": "cortex,pg_catalog,public"})
    try:
        async with pool.acquire() as conn:
            now = datetime.now(timezone.utc)
            await conn.execute(
                """
                INSERT INTO papers
                    (id, tenant_id, user_id, arxiv_id, source_revision, title,
                     abstract_en, status, created_at, updated_at, version)
                VALUES ($1, $2, $3, '2608.20627', 'v1', 'Test Paper',
                        'English abstract', 'report_ready', $4, $4, 3)
                """,
                paper_id, tenant_id, user_id, now,
            )
        repository = AsyncpgReportPipelineRepository(pool)
        submission = await repository.submit(
            tenant_id=str(tenant_id), user_id=str(user_id), paper_id=paper_id,
            pipeline_version="prose_summary_v1", idempotency_key="report-submit-format-0001",
            correlation_id=correlation_id,
        )

        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT business_key FROM job_queue WHERE job_id = $1",
                submission.job_id,
            )
            paper = await conn.fetchrow("SELECT status FROM papers WHERE id = $1", paper_id)
        assert submission.pipeline_version == "prose_summary_v1"
        assert row["business_key"] == report_business_key("prose_summary_v1", paper_id)
        assert paper["status"] == "processing"
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_submission_without_version_uses_settings_default(empty_db):
    del empty_db
    tenant_id, user_id, paper_id, correlation_id = (uuid4() for _ in range(4))
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings={"search_path": "cortex,pg_catalog,public"})
    try:
        async with pool.acquire() as conn:
            now = datetime.now(timezone.utc)
            await conn.execute(
                """
                INSERT INTO papers
                    (id, tenant_id, user_id, arxiv_id, source_revision, title,
                     abstract_en, status, created_at, updated_at, version)
                VALUES ($1, $2, $3, '2601.20001', 'v1', 'Default format paper',
                        'English abstract', 'accepted', $4, $4, 1)
                """,
                paper_id, tenant_id, user_id, now,
            )
            await conn.execute(
                """
                INSERT INTO user_settings
                    (id, tenant_id, user_id, timezone, fetch_time,
                     notification_time, reminder_time, generation_config,
                     personalization_config, version)
                VALUES ($1, $2, $3, 'Asia/Jakarta', '08:00', '09:00', '10:00',
                        '{"default_pipeline_version": "aspect_matrix_v1"}'::jsonb,
                        '{}'::jsonb, 1)
                """,
                uuid4(), tenant_id, user_id,
            )

        repository = AsyncpgReportPipelineRepository(pool)
        submission = await repository.submit(
            tenant_id=str(tenant_id), user_id=str(user_id), paper_id=paper_id,
            pipeline_version=None, idempotency_key="report-default-key-0001",
            correlation_id=correlation_id,
        )

        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT business_key FROM job_queue WHERE job_id = $1",
                submission.job_id,
            )
        assert submission.pipeline_version == "aspect_matrix_v1"
        assert row["business_key"] == report_business_key("aspect_matrix_v1", paper_id)
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_format_report_read_returns_label_without_rendered_html(empty_db):
    del empty_db
    tenant_id, user_id, paper_id = (uuid4() for _ in range(3))
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings={"search_path": "cortex,pg_catalog,public"})
    try:
        report_id = uuid4()
        job_id = uuid4()
        generated_at = datetime(2026, 2, 1, tzinfo=timezone.utc)
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO papers
                    (id, tenant_id, user_id, arxiv_id, source_revision, title, status)
                VALUES ($1, $2, $3, 'format-read', 'v1', 'Format paper', 'report_ready')
                """,
                paper_id, tenant_id, user_id,
            )
            await conn.execute(
                """
                INSERT INTO job_queue
                    (job_id, tenant_id, user_id, job_type, business_key,
                     idempotency_key, contract_version, status)
                VALUES ($1, $2, $3, 'report_generation_v2', $4, $5, '2.0', 'succeeded')
                """,
                job_id, tenant_id, user_id,
                report_business_key("prose_summary_v1", paper_id),
                "format-read-key-000001",
            )
            await conn.execute(
                """
                INSERT INTO reports
                    (id, tenant_id, user_id, paper_id, job_id, pipeline_version,
                     content_markdown, content_hash, status, generated_at)
                VALUES ($1, $2, $3, $4, $5, 'prose_summary_v1', '# Prose', 'hash-prose',
                        'report_ready', $6)
                """,
                report_id, tenant_id, user_id, paper_id, job_id, generated_at,
            )
            await conn.execute(
                """
                INSERT INTO report_pipeline_artifacts
                    (id, report_id, tenant_id, user_id, job_id, run_id,
                     pipeline_version, graph_version, source_hash, format_payload)
                VALUES ($1, $2, $3, $4, $5, $6, 'prose_summary_v1',
                        'prose-summary-graph-v1', 'source-hash', '{"gate": {"passed": true}}'::jsonb)
                """,
                uuid4(), report_id, tenant_id, user_id, job_id, uuid4(),
            )

        repository = AsyncpgReportPipelineRepository(pool)
        artifact = await repository.get_report(
            tenant_id=str(tenant_id), user_id=str(user_id), report_id=report_id
        )
        listing = await repository.list_reports(
            tenant_id=str(tenant_id), user_id=str(user_id), cursor=None, page_size=10
        )

        assert artifact.pipeline_version == "prose_summary_v1"
        assert artifact.format_label == "Prose Summary"
        assert artifact.html_content is None
        assert artifact.markdown_content == "# Prose"
        assert [item.pipeline_version for item in listing.items] == ["prose_summary_v1"]
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_v2_report_list_is_keyset_paginated_and_scope_filtered(empty_db):
    del empty_db
    tenant_id, user_id, other_user, paper_id = (uuid4() for _ in range(4))
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings={"search_path": "cortex,pg_catalog,public"})
    try:
        async with pool.acquire() as conn:
            for index, owner_id in enumerate((user_id, user_id, other_user)):
                paper = uuid4()
                job_id = uuid4()
                report_id = uuid4()
                generated_at = datetime(2026, 1, 3 - index, tzinfo=timezone.utc)
                await conn.execute(
                    """
                    INSERT INTO papers
                        (id, tenant_id, user_id, arxiv_id, source_revision, title, status)
                    VALUES ($1, $2, $3, $4, 'v1', $5, 'report_ready')
                    """,
                    paper, tenant_id, owner_id, f"list-{index}", f"List paper {index}",
                )
                await conn.execute(
                    """
                    INSERT INTO job_queue
                        (job_id, tenant_id, user_id, job_type, business_key,
                         idempotency_key, contract_version, status)
                    VALUES ($1, $2, $3, 'report_generation_v2', $4, $5, '2.0', 'succeeded')
                    """,
                    job_id, tenant_id, owner_id,
                    report_business_key("html_single_paper_v2", paper),
                    f"list-key-{index:012d}",
                )
                await conn.execute(
                    """
                    INSERT INTO reports
                        (id, tenant_id, user_id, paper_id, job_id, pipeline_version,
                         content_markdown, content_hash, status, generated_at)
                    VALUES ($1, $2, $3, $4, $5, 'html_single_paper_v2', $6, $7,
                            'report_ready', $8)
                    """,
                    report_id, tenant_id, owner_id, paper, job_id,
                    f"# Report {index}\n\nSummary {index}", f"hash-{index}", generated_at,
                )
                await conn.execute(
                    """
                    INSERT INTO report_pipeline_artifacts
                        (id, report_id, tenant_id, user_id, job_id, run_id,
                         pipeline_version, graph_version, source_hash,
                         normalized_paper_json, content_plan_json, structure_plan_json,
                         section_bodies_json, quality_result_json, provider_summary_json,
                         signal_json, checkpoint_json, provenance_json,
                         rendered_html, rendered_html_hash)
                    VALUES ($1, $2, $3, $4, $5, $6, 'html_single_paper_v2',
                            'graph-v1', 'source-hash', '{}'::jsonb, '{}'::jsonb,
                            '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb,
                            '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '<article>safe</article>',
                            'sha256:' || repeat('a', 64))
                    """,
                    uuid4(), report_id, tenant_id, owner_id, job_id, uuid4(),
                )

        repository = AsyncpgReportPipelineRepository(pool)
        first = await repository.list_reports(
            tenant_id=str(tenant_id), user_id=str(user_id), cursor=None, page_size=1
        )
        assert len(first.items) == 1
        assert first.next_cursor is not None
        assert first.items[0].summary == "Summary 0"
        assert "content_markdown" not in first.items[0].model_dump()

        second = await repository.list_reports(
            tenant_id=str(tenant_id), user_id=str(user_id),
            cursor=first.next_cursor, page_size=1,
        )
        assert len(second.items) == 1
        assert second.items[0].summary == "Summary 1"
        assert second.next_cursor is None
    finally:
        await pool.close()
