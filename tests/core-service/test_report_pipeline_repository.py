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
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"])
    try:
        async with pool.acquire() as conn:
            now = datetime.now(timezone.utc)
            await conn.execute(
                """
                INSERT INTO papers
                    (id, tenant_id, user_id, arxiv_id, source_revision, title,
                     abstract_en, status, created_at, updated_at, version)
                VALUES ($1, $2, $3, '2401.12345', 'v1', 'Test Paper',
                        'English abstract', 'processing', $4, $4, 1)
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
        assert row["job_type"] == V2_REPORT_JOB_TYPE
        assert row["business_key"] == report_business_key("html_single_paper_v2", paper_id)
        assert row["contract_version"] == "2.0"
    finally:
        await pool.close()
