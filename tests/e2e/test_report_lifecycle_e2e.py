"""E2E siklus hidup laporan: kegagalan retryable, retry manual, delete, dan rating."""

from __future__ import annotations

import pytest

from tests.e2e import seed

_PIPELINE = "html_single_paper_v2"


async def _accepted_paper(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    papers = await seed.seed_papers(
        harness.pool, tenant_id, user_id, ("2601.00031",), status="accepted"
    )
    return tenant_id, user_id, papers[0]


async def _generate(harness, user_id, paper_id, key):
    return await harness.core.post(
        "/v1/reports/generate",
        json={"paper_id": str(paper_id), "pipeline_version": _PIPELINE},
        headers=harness.auth_headers(user_id, idempotency_key=key),
    )


@pytest.mark.asyncio
async def test_provider_exhaustion_is_retryable_then_manual_retry_succeeds(harness):
    """Kegagalan provider menjadi retryable, lalu retry manual menyelesaikan report."""

    tenant_id, user_id, paper_id = await _accepted_paper(harness)
    harness.stage_transport.fail_all = True

    submission = await _generate(harness, user_id, paper_id, "e2e-lifecycle-fail-1")
    job_id = submission.json()["job_id"]
    await harness.drain()

    async with harness.pool.acquire() as conn:
        status = await conn.fetchval("SELECT status::text FROM job_queue WHERE job_id=$1", job_id)
        error_reason = await conn.fetchval(
            "SELECT error_reason FROM job_queue WHERE job_id=$1", job_id
        )

    assert status == "retryable"
    assert error_reason

    harness.stage_transport.fail_all = False
    retry = await harness.core.post(
        f"/v1/reports/jobs/{job_id}/retry", headers=harness.auth_headers(user_id)
    )
    assert retry.status_code == 200, retry.text

    await harness.drain()

    async with harness.pool.acquire() as conn:
        final_status = await conn.fetchval(
            "SELECT status::text FROM job_queue WHERE job_id=$1", job_id
        )
        paper_status = await conn.fetchval("SELECT status::text FROM papers WHERE id=$1", paper_id)
        reports = await conn.fetchval("SELECT count(*) FROM reports WHERE paper_id=$1", paper_id)

    assert final_status == "succeeded"
    assert paper_status == "report_ready"
    assert reports == 1


@pytest.mark.asyncio
async def test_delete_and_rating_affect_report(harness):
    """Rating tersimpan lalu delete menombstone report dari pembacaan."""

    tenant_id, user_id, paper_id = await _accepted_paper(harness)

    submission = await _generate(harness, user_id, paper_id, "e2e-lifecycle-ready-1")
    await harness.drain()

    async with harness.pool.acquire() as conn:
        report_id = await conn.fetchval("SELECT id FROM reports WHERE paper_id=$1", paper_id)
    assert report_id is not None

    read = await harness.core.get(
        f"/v1/reports/{report_id}", headers=harness.auth_headers(user_id)
    )
    assert read.status_code == 200, read.text

    rating = await harness.core.put(
        f"/v1/reports/{report_id}/rating",
        headers=harness.auth_headers(user_id),
        json={"score": 8},
    )
    assert rating.status_code == 200, rating.text

    delete = await harness.core.delete(
        f"/v1/reports/{report_id}", headers=harness.auth_headers(user_id)
    )
    assert delete.status_code == 204, delete.text

    gone = await harness.core.get(
        f"/v1/reports/{report_id}", headers=harness.auth_headers(user_id)
    )
    assert gone.status_code == 404, gone.text
