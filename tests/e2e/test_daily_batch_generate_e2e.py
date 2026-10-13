"""E2E generate batch daftar harian: idempotensi, kuota, dan exclusion sisa paper."""

from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from tests.e2e import seed


JAKARTA = ZoneInfo("Asia/Jakarta")


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


async def _prepare(harness, arxiv_ids=("2601.00001", "2601.00002", "2601.00003")):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id)
    papers = await seed.seed_offered_papers(harness.pool, tenant_id, user_id, _today(), arxiv_ids)
    return tenant_id, user_id, papers


@pytest.mark.asyncio
async def test_batch_generate_queues_reports_and_excludes_unselected(harness):
    tenant_id, user_id, papers = await _prepare(harness)
    selected_ids = [str(papers[0][0]), str(papers[1][0])]
    headers = harness.auth_headers(user_id, idempotency_key="e2e-batch-generate-0001")

    response = await harness.core.post(
        f"/v1/daily-lists/{_today().isoformat()}/generate",
        json={"paper_ids": selected_ids},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["generated_count"] == 2
    assert body["skipped_count"] == 1
    assert {item["paper_id"] for item in body["generated_papers"]} == set(selected_ids)

    async with harness.pool.acquire() as conn:
        report_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type='report_generation_v2'",
            tenant_id,
            user_id,
        )
        proxy_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type='triage.proxy_interest_score'",
            tenant_id,
            user_id,
        )
        exclusions = await conn.fetch(
            "SELECT reason FROM exclusions WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        examples = await conn.fetch(
            "SELECT label_source FROM training_examples WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        quota_units = await conn.fetchval(
            """SELECT COALESCE(sum(units),0) FROM quota_usage_log
               WHERE tenant_id=$1 AND user_id=$2 AND capability='daily-list-report-generation'""",
            tenant_id,
            user_id,
        )
        processing = await conn.fetchval(
            "SELECT count(*) FROM papers WHERE tenant_id=$1 AND user_id=$2 AND status='processing'",
            tenant_id,
            user_id,
        )

    assert report_jobs == 2
    assert proxy_jobs == 2
    assert [row["reason"] for row in exclusions] == ["unselected_daily"]
    assert {row["label_source"] for row in examples} == {"triage_manual"}
    assert int(quota_units) == 2
    assert processing == 2

    listed = await harness.core.get(
        f"/v1/daily-lists/{_today().isoformat()}", headers=harness.auth_headers(user_id)
    )
    assert listed.status_code == 200, listed.text
    states = {item["id"]: item["triage_state"] for item in listed.json()["items"]}
    assert states[str(papers[0][0])] == "selected"
    assert states[str(papers[1][0])] == "selected"
    assert states[str(papers[2][0])] == "skipped"


@pytest.mark.asyncio
async def test_batch_generate_is_idempotent_for_repeated_key(harness):
    tenant_id, user_id, papers = await _prepare(harness)
    selected_ids = [str(papers[0][0]), str(papers[2][0])]
    headers = harness.auth_headers(user_id, idempotency_key="e2e-batch-generate-0002")
    payload = {"paper_ids": selected_ids}

    first = await harness.core.post(
        f"/v1/daily-lists/{_today().isoformat()}/generate", json=payload, headers=headers
    )
    second = await harness.core.post(
        f"/v1/daily-lists/{_today().isoformat()}/generate", json=payload, headers=headers
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["generated_papers"] == second.json()["generated_papers"]

    async with harness.pool.acquire() as conn:
        report_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type='report_generation_v2'",
            tenant_id,
            user_id,
        )
        exclusions = await conn.fetchval(
            "SELECT count(*) FROM exclusions WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        examples = await conn.fetchval(
            "SELECT count(*) FROM training_examples WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        quota_units = await conn.fetchval(
            """SELECT COALESCE(sum(units),0) FROM quota_usage_log
               WHERE tenant_id=$1 AND user_id=$2 AND capability='daily-list-report-generation'""",
            tenant_id,
            user_id,
        )
        decisions = await conn.fetchval(
            "SELECT count(*) FROM triage_decisions WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    assert report_jobs == 2
    assert exclusions == 1
    assert examples == 2
    assert int(quota_units) == 2
    assert decisions == 2


@pytest.mark.asyncio
async def test_batch_generate_rejects_unknown_paper_and_missing_list(harness):
    tenant_id, user_id, papers = await _prepare(harness)
    headers = harness.auth_headers(user_id, idempotency_key="e2e-batch-generate-0003")

    unknown = await harness.core.post(
        f"/v1/daily-lists/{_today().isoformat()}/generate",
        json={"paper_ids": [str(papers[0][0]), str(uuid4())]},
        headers=headers,
    )
    assert unknown.status_code == 422, unknown.text

    async with harness.pool.acquire() as conn:
        report_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type='report_generation_v2'",
            tenant_id,
            user_id,
        )
        exclusions = await conn.fetchval(
            "SELECT count(*) FROM exclusions WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
    assert report_jobs == 0
    assert exclusions == 0

    missing = await harness.core.post(
        "/v1/daily-lists/2020-01-01/generate",
        json={"paper_ids": [str(papers[0][0])]},
        headers=headers,
    )
    assert missing.status_code == 404, missing.text
