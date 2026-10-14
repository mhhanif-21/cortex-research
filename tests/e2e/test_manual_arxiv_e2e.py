"""E2E laporan manual arXiv: identifier, URL, withdrawn, duplikat, kuota, not found."""

from __future__ import annotations

from uuid import uuid4

import pytest

from tests.e2e import fakes, seed


async def _prepare(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    return tenant_id, user_id


async def _submit(harness, user_id, arxiv_input, key, *, withdrawn_confirmation=False):
    return await harness.core.post(
        "/v1/papers/manual",
        json={"arxiv_input": arxiv_input, "withdrawn_confirmation": withdrawn_confirmation},
        headers=harness.auth_headers(user_id, idempotency_key=key),
    )


@pytest.mark.asyncio
async def test_url_input_generates_report(harness):
    """Input berupa URL arXiv absolut juga menghasilkan report siap baca."""

    tenant_id, user_id = await _prepare(harness)

    response = await _submit(
        harness,
        user_id,
        "https://arxiv.org/abs/2601.00009v1",
        "e2e-manual-url-0001",
    )
    assert response.status_code == 202, response.text
    paper_id = response.json()["paper_id"]

    await harness.drain()

    async with harness.pool.acquire() as conn:
        status = await conn.fetchval("SELECT status::text FROM papers WHERE id=$1", paper_id)
        decision = await conn.fetchrow("SELECT decision,decision_actor,decided_at FROM papers WHERE id=$1", paper_id)
        report = await conn.fetchval("SELECT count(*) FROM reports WHERE paper_id=$1", paper_id)

    assert status == "report_ready"
    assert (decision["decision"], decision["decision_actor"]) == ("selected", "user")
    assert decision["decided_at"] is not None
    assert report == 1


@pytest.mark.asyncio
async def test_withdrawn_requires_confirmation(harness):
    """Paper withdrawn ditolak 409 tanpa konfirmasi lalu diterima dengan konfirmasi."""

    tenant_id, user_id = await _prepare(harness)
    harness.set_arxiv_adapter(fakes.FakeArxivMetadataAdapter(withdrawn=True))

    rejected = await _submit(harness, user_id, "2601.00010", "e2e-manual-wd-0001")
    assert rejected.status_code == 409, rejected.text

    accepted = await _submit(
        harness,
        user_id,
        "2601.00010",
        "e2e-manual-wd-0002",
        withdrawn_confirmation=True,
    )
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["outcome"] == "queued"
    async with harness.pool.acquire() as conn:
        decision = await conn.fetchrow(
            "SELECT decision,decision_actor FROM papers WHERE tenant_id=$1 AND user_id=$2 AND arxiv_id='2601.00010'",
            tenant_id,
            user_id,
        )
    assert (decision["decision"], decision["decision_actor"]) == ("selected", "user")


@pytest.mark.asyncio
async def test_duplicate_submission_reuses_active_job(harness):
    """Submit kedua memakai ulang job report aktif, bukan membuat job ganda."""

    tenant_id, user_id = await _prepare(harness)

    first = await _submit(harness, user_id, "2601.00011", "e2e-manual-dup-0001")
    second = await _submit(harness, user_id, "2601.00011", "e2e-manual-dup-0002")
    assert first.status_code == 202 and second.status_code == 202
    assert first.json()["job_id"] == second.json()["job_id"]

    async with harness.pool.acquire() as conn:
        jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2' AND tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    assert jobs == 1


@pytest.mark.asyncio
async def test_not_found_returns_404(harness):
    """Identifier yang tidak ditemukan menghasilkan 404 tanpa job."""

    tenant_id, user_id = await _prepare(harness)
    harness.set_arxiv_adapter(fakes.FakeArxivMetadataAdapter(not_found=True))

    response = await _submit(harness, user_id, "2601.99999", "e2e-manual-404-0001")
    assert response.status_code == 404, response.text

    async with harness.pool.acquire() as conn:
        jobs = await conn.fetchval("SELECT count(*) FROM job_queue")
    assert jobs == 0


@pytest.mark.asyncio
async def test_quota_exceeded_defers_paper(harness):
    """Kuota harian habis menyebabkan paper ditunda tanpa job report."""

    tenant_id, user_id = await _prepare(harness)

    async with harness.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO quota_usage_log
               (id, tenant_id, user_id, capability, provider, period_start, units, correlation_id)
               VALUES ($1,$2,$3,'manual-report-generation','gemini',CURRENT_DATE,50,$4)""",
            uuid4(),
            tenant_id,
            user_id,
            uuid4(),
        )

    response = await _submit(harness, user_id, "2601.00012", "e2e-manual-quota-0001")
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["outcome"] == "deferred"
    assert body["job_id"] is None

    async with harness.pool.acquire() as conn:
        status = await conn.fetchval("SELECT status::text FROM papers WHERE id=$1", body["paper_id"])
        decision = await conn.fetchrow("SELECT decision,decision_actor FROM papers WHERE id=$1", body["paper_id"])
        report_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'"
        )

    assert status == "deferred"
    assert (decision["decision"], decision["decision_actor"]) == ("selected", "user")
    assert report_jobs == 0
