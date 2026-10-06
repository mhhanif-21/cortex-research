"""Smoke E2E: alur penuh HTTP Core sampai report siap melalui worker asli."""

from __future__ import annotations

import uuid

import pytest

from tests.e2e import seed


@pytest.mark.asyncio
async def test_manual_arxiv_report_runs_end_to_end(harness):
    """Paper manual arXiv menghasilkan job, dieksekusi worker, dan report terbaca."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)

    submit = await harness.core.post(
        "/v1/papers/manual",
        json={"arxiv_input": "2601.00001", "withdrawn_confirmation": False},
        headers=harness.auth_headers(user_id, idempotency_key="e2e-manual-000000001"),
    )
    assert submit.status_code == 202, submit.text
    body = submit.json()
    assert body["outcome"] == "queued"
    paper_id = body["paper_id"]
    job_id = body["job_id"]

    processed = await harness.drain()
    assert processed >= 1

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval(
            "SELECT status::text FROM papers WHERE id = $1", uuid.UUID(paper_id)
        )
        report = await conn.fetchrow(
            "SELECT id, status FROM reports WHERE paper_id = $1", uuid.UUID(paper_id)
        )
        job_status = await conn.fetchval(
            "SELECT status::text FROM job_queue WHERE job_id = $1", uuid.UUID(job_id)
        )
        call_count = await conn.fetchval(
            "SELECT count(*) FROM llm_call_log WHERE job_id = $1", uuid.UUID(job_id)
        )

    assert paper_status == "report_ready"
    assert job_status == "succeeded"
    assert report is not None and report["status"] == "report_ready"
    assert call_count and call_count > 0

    read = await harness.core.get(
        f"/v1/reports/{report['id']}", headers=harness.auth_headers(user_id)
    )
    assert read.status_code == 200, read.text
    artifact = read.json()
    assert artifact["paper_id"] == paper_id
    assert artifact["markdown_content"]
    assert artifact["html_content"]
