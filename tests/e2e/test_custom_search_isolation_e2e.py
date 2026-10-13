"""E2E isolasi custom search: sesi pengguna lain pada tenant sama harus ditolak."""

from __future__ import annotations

from uuid import uuid4

import pytest

from tests.e2e import seed


async def _prepare(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    return tenant_id, user_id


async def _seed_same_tenant_user(harness, tenant_id):
    other_id = uuid4()
    await seed.seed_scope(harness.pool, tenant_id, other_id)
    await seed.seed_model_routes(harness.pool, tenant_id, other_id)
    return other_id


@pytest.mark.asyncio
async def test_foreign_user_cannot_generate_from_another_session(harness):
    """Pengguna lain pada tenant sama ditolak 400 tanpa menulis data apa pun."""

    tenant_id, owner_id = await _prepare(harness)
    intruder_id = await _seed_same_tenant_user(harness, tenant_id)

    search = await harness.core.post(
        "/v1/custom-search",
        json={"category_key": "nlp", "max_results": 2},
        headers=harness.auth_headers(owner_id),
    )
    assert search.status_code == 200, search.text
    body = search.json()
    owner_candidate = body["candidates"][0]["candidate_id"]

    response = await harness.core.post(
        f"/v1/custom-search/{body['session_id']}/generate",
        json={"selected_candidate_ids": [owner_candidate]},
        headers=harness.auth_headers(intruder_id, idempotency_key="e2e-intruder-0001"),
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "bad_request"
    assert "candidates" not in response.json()

    async with harness.pool.acquire() as conn:
        report_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'"
        )
        proxy_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE job_type='triage.proxy_interest_score'"
        )
        quota_units = await conn.fetchval("SELECT COALESCE(sum(units),0) FROM quota_usage_log")
        intruder_papers = await conn.fetchval(
            "SELECT count(*) FROM papers WHERE user_id=$1", intruder_id
        )
        touched = await conn.fetchval(
            "SELECT count(*) FROM custom_search_candidates WHERE session_id=$1"
            " AND user_action IS NOT NULL",
            body["session_id"],
        )
    assert report_jobs == 0
    assert proxy_jobs == 0
    assert quota_units == 0
    assert intruder_papers == 0
    assert touched == 0


@pytest.mark.asyncio
async def test_other_user_search_does_not_leak_history(harness):
    """Riwayat kandidat satu pengguna tidak memengaruhi hasil pencarian pengguna lain."""

    tenant_id, owner_id = await _prepare(harness)
    intruder_id = await _seed_same_tenant_user(harness, tenant_id)

    first = await harness.core.post(
        "/v1/custom-search",
        json={"category_key": "computer-vision", "max_results": 2},
        headers=harness.auth_headers(owner_id),
    )
    assert first.status_code == 200, first.text
    assert len(first.json()["candidates"]) == 2

    second = await harness.core.post(
        "/v1/custom-search",
        json={"category_key": "computer-vision", "max_results": 2},
        headers=harness.auth_headers(intruder_id),
    )
    assert second.status_code == 200, second.text
    body = second.json()
    assert len(body["candidates"]) == 2
    assert body["total_excluded"] == 0
