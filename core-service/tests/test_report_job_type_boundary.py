"""Pengujian PostgreSQL untuk identitas dan isolasi job pada API laporan."""

import os
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
from core_service.domain.report_pipeline_repository import AsyncpgReportPipelineRepository
from core_service.domain.report_pipeline_base import ReportPipelineNotFoundError


@pytest_asyncio.fixture
async def report_job():
    """Menyediakan paper nyata tanpa artefak dan job baru dalam scope terisolasi."""
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    tenant, user, paper, job = (uuid4() for _ in range(4))
    await pool.execute(
        """INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,published_at,status)
        VALUES($1,$2,$3,$4,'v1','Queued paper','["Author"]','Abstract',now(),'processing')""",
        paper, tenant, user, f"2601.{paper.int}",
    )
    await pool.execute(
        """INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status,correlation_id)
        VALUES($1,$2,$3,'report_generation_v2',$4,$5,'2.0','queued',$6)""",
        job, tenant, user, f"report:prose_summary_v1:{paper}", str(job), uuid4(),
    )
    try:
        yield pool, AsyncpgReportPipelineRepository(pool), tenant, user, paper, job
    finally:
        await pool.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["queued", "running", "retryable"])
async def test_unpublished_report_job_has_paper_metadata(report_job, status):
    """Metadata paper dan format tersedia sebelum laporan dipublikasikan."""
    pool, repo, tenant, user, paper, job = report_job
    await pool.execute("UPDATE job_queue SET status=$2, error_reason='internal https://provider.invalid?key=private' WHERE job_id=$1", job, status)
    result = await repo.get_status(tenant_id=str(tenant), user_id=str(user), report_id=job)
    assert (result.paper_id, result.paper_title, result.paper_authors) == (paper, "Queued paper", ["Author"])
    assert result.pipeline_version == "prose_summary_v1" and result.report_id is None
    assert result.failure_code == result.error_reason == "UNKNOWN_FAILURE"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["nonreport", "invalid_uuid", "invalid_format", "foreign_user", "foreign_tenant", "foreign_paper"])
async def test_status_and_retry_reject_invalid_identity_without_mutation(report_job, kind):
    """Job salah tipe, business key, atau scope tidak dapat dibaca maupun dicoba ulang."""
    pool, repo, tenant, user, paper, job = report_job
    key = f"report:prose_summary_v1:{paper}"
    if kind == "invalid_uuid":
        key = "report:prose_summary_v1:not-a-uuid"
    if kind == "invalid_format":
        key = f"report:custom:{paper}"
    if kind == "foreign_paper":
        await pool.execute("UPDATE papers SET tenant_id=$2 WHERE id=$1", paper, uuid4())
    await pool.execute("UPDATE job_queue SET status='retryable',job_type=$2,business_key=$3 WHERE job_id=$1", job, "daily_fetch" if kind == "nonreport" else "report_generation_v2", key)
    before = dict(await pool.fetchrow("SELECT * FROM job_queue WHERE job_id=$1", job))
    scope = dict(tenant_id=str(uuid4() if kind == "foreign_tenant" else tenant), user_id=str(uuid4() if kind == "foreign_user" else user))
    with pytest.raises(ReportPipelineNotFoundError):
        await repo.get_status(**scope, report_id=job)
    with pytest.raises(ReportPipelineNotFoundError):
        await repo.retry_job(**scope, job_id=job)
    assert dict(await pool.fetchrow("SELECT * FROM job_queue WHERE job_id=$1", job)) == before
    assert await pool.fetchval("SELECT count(*) FROM report_admissions WHERE job_id=$1", job) == 0
    assert await pool.fetchval("SELECT count(*) FROM job_events WHERE job_id=$1", job) == 0


@pytest.mark.asyncio
async def test_valid_report_retry_keeps_metadata_and_reserves_once(report_job):
    """Gerbang identitas tetap menerima retry laporan sah tanpa kehilangan metadata paper."""
    pool, repo, tenant, user, paper, job = report_job
    await pool.execute("UPDATE job_queue SET status='retryable' WHERE job_id=$1", job)
    result = await repo.retry_job(tenant_id=str(tenant), user_id=str(user), job_id=job)
    assert result.status == "queued" and result.paper_id == paper
    assert result.paper_title == "Queued paper" and result.pipeline_version == "prose_summary_v1"
    assert await pool.fetchval("SELECT count(*) FROM report_admissions WHERE job_id=$1", job) == 1
