"""E2E generate laporan langsung via paper ID: eligibilitas, konflik, dan dedup job."""

from __future__ import annotations

import pytest

from tests.e2e import seed

_PIPELINE = "html_single_paper_v2"


async def _prepare(harness, *, status: str, arxiv_ids=("2601.00021",)):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    papers = await seed.seed_papers(
        harness.pool, tenant_id, user_id, arxiv_ids, status=status
    )
    return tenant_id, user_id, papers


async def _generate(harness, user_id, paper_id, key: str):
    return await harness.core.post(
        "/v1/reports/generate",
        json={"paper_id": str(paper_id), "pipeline_version": _PIPELINE},
        headers=harness.auth_headers(user_id, idempotency_key=key),
    )


@pytest.mark.asyncio
async def test_accepted_paper_generates_report(harness):
    """Paper berstatus accepted dapat di-generate dan menghasilkan report siap."""

    tenant_id, user_id, papers = await _prepare(harness, status="accepted")

    response = await _generate(harness, user_id, papers[0], "e2e-generate-accepted")
    assert response.status_code == 202, response.text
    assert response.json()["paper_id"] == str(papers[0])

    await harness.drain()

    async with harness.pool.acquire() as conn:
        status = await conn.fetchval("SELECT status::text FROM papers WHERE id=$1", papers[0])
        report = await conn.fetchval("SELECT count(*) FROM reports WHERE paper_id=$1", papers[0])

    assert status == "report_ready"
    assert report == 1


@pytest.mark.asyncio
async def test_processing_paper_conflicts(harness):
    """Paper yang sedang diproses menolak generate dengan 409."""

    tenant_id, user_id, papers = await _prepare(harness, status="processing")

    response = await _generate(harness, user_id, papers[0], "e2e-generate-processing")
    assert response.status_code == 409, response.text


@pytest.mark.asyncio
async def test_report_ready_paper_conflicts(harness):
    """Paper yang sudah punya laporan v2 menolak generate format yang sama dengan 409."""

    tenant_id, user_id, papers = await _prepare(harness, status="report_ready")
    async with harness.pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO reports
                (id, tenant_id, user_id, paper_id, pipeline_version,
                 content_markdown, content_hash, status)
            VALUES (gen_random_uuid(), $1, $2, $3, 'html_single_paper_v2',
                    '# committed', 'hash-committed', 'report_ready')
            """,
            tenant_id, user_id, papers[0],
        )

    response = await _generate(harness, user_id, papers[0], "e2e-generate-ready")
    assert response.status_code == 409, response.text


@pytest.mark.asyncio
async def test_repeat_generate_reuses_active_job(harness):
    """Idempotency key berbeda tetap memakai job aktif yang sama."""

    tenant_id, user_id, papers = await _prepare(harness, status="accepted")

    first = await _generate(harness, user_id, papers[0], "e2e-generate-reuse-1")
    second = await _generate(harness, user_id, papers[0], "e2e-generate-reuse-2")
    assert first.status_code == 202 and second.status_code == 202
    assert first.json()["job_id"] == second.json()["job_id"]

    async with harness.pool.acquire() as conn:
        jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'"
        )

    assert jobs == 1
