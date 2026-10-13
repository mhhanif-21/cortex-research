"""E2E kuota generate custom search: tolak utuh sebelum ada job atau debit."""

from __future__ import annotations

import pytest

from tests.e2e import seed


async def _prepare(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    return tenant_id, user_id


async def _search(harness, user_id, category_key: str, max_results: int):
    return await harness.core.post(
        "/v1/custom-search",
        json={"category_key": category_key, "max_results": max_results},
        headers=harness.auth_headers(user_id),
    )


async def _generate(harness, user_id, session_id: str, candidate_ids: list[str], key: str):
    return await harness.core.post(
        f"/v1/custom-search/{session_id}/generate",
        json={"selected_candidate_ids": candidate_ids},
        headers=harness.auth_headers(user_id, idempotency_key=key),
    )


@pytest.mark.asyncio
async def test_generate_rejects_whole_request_when_daily_quota_exceeded(harness, monkeypatch):
    """Permintaan melebihi cap harian ditolak 429 tanpa job atau debit parsial."""

    tenant_id, user_id = await _prepare(harness)
    monkeypatch.setenv("CUSTOM_SEARCH_REPORT_DAILY_QUOTA", "1")

    search = await _search(harness, user_id, "machine-learning", 2)
    assert search.status_code == 200, search.text
    body = search.json()
    selected = [candidate["candidate_id"] for candidate in body["candidates"]]
    assert len(selected) == 2

    rejected = await _generate(harness, user_id, body["session_id"], selected, "e2e-quota-block-0001")
    assert rejected.status_code == 429, rejected.text
    assert rejected.json()["error"]["code"] == "quota_exhausted"

    async with harness.pool.acquire() as conn:
        report_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'"
        )
        proxy_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE job_type='triage.proxy_interest_score'"
        )
        quota_units = await conn.fetchval("SELECT COALESCE(sum(units),0) FROM quota_usage_log")
        session_status = await conn.fetchval(
            "SELECT status FROM custom_search_sessions WHERE id=$1", body["session_id"]
        )
    assert report_jobs == 0
    assert proxy_jobs == 0
    assert quota_units == 0
    assert session_status == "active"

    allowed = await _generate(harness, user_id, body["session_id"], [selected[0]], "e2e-quota-fit-0001")
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["generated_count"] == 1

    async with harness.pool.acquire() as conn:
        quota_units = await conn.fetchval("SELECT COALESCE(sum(units),0) FROM quota_usage_log")
    assert quota_units == 1

    second = await _search(harness, user_id, "machine-learning", 1)
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert len(second_body["candidates"]) == 1

    exceeded = await _generate(
        harness,
        user_id,
        second_body["session_id"],
        [second_body["candidates"][0]["candidate_id"]],
        "e2e-quota-cap-0002",
    )
    assert exceeded.status_code == 429, exceeded.text
    assert exceeded.json()["error"]["code"] == "quota_exhausted"
