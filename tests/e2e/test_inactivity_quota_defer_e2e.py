"""E2E kuota manual harian: aksi Terima dialihkan menjadi Tunda lalu dapat diregenerasi."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from core_service.infrastructure.triage_runtime import MANUAL_REPORT_QUOTA_CAPABILITY
from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")
_PIPELINE = "html_single_paper_v2"


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


@pytest.mark.asyncio
async def test_accept_defers_when_manual_quota_exhausted_then_regenerates(harness):
    """Kuota manual penuh mengubah accept menjadi defer dan regenerate berjalan setelah reset."""

    tenant_id, user_id = seed.new_scope()
    quota = int(os.environ.get("MANUAL_REPORT_DAILY_QUOTA", "50"))
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool, tenant_id, user_id, personalization_config={"training_help": True}
    )
    papers = await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, _today(), ("2601.00051",)
    )
    paper_id = papers[0][0]

    async with harness.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO quota_usage_log
               (id, tenant_id, user_id, capability, provider, period_start, units, correlation_id)
               VALUES ($1,$2,$3,$4,'gemini',CURRENT_DATE,$5,$6)""",
            uuid4(),
            tenant_id,
            user_id,
            MANUAL_REPORT_QUOTA_CAPABILITY,
            quota,
            uuid4(),
        )

    triage_headers = harness.auth_headers(user_id, correlation_id=uuid4())
    triage_headers["Idempotency-Key"] = "e2e-quota-defer-0001"
    triage = await harness.core.post(
        f"/v1/papers/{paper_id}/triage",
        json={"action": "accept", "interest_score": 8},
        headers=triage_headers,
    )
    assert triage.status_code == 200, triage.text
    assert triage.json()["action"] == "defer"
    assert triage.json()["score_source"] == "manual"

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval(
            "SELECT status::text FROM papers WHERE id=$1", paper_id
        )
        decision_action = await conn.fetchval(
            "SELECT action FROM triage_decisions WHERE paper_id=$1", paper_id
        )
        report_jobs = await conn.fetchval(
            "SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2' "
            "AND tenant_id=$1 AND user_id=$2 AND business_key LIKE '%' || $3",
            tenant_id,
            user_id,
            str(paper_id),
        )
        audit = await conn.fetchrow(
            "SELECT metadata->>'quota_deferred' AS quota_deferred FROM audit_log "
            "WHERE tenant_id=$1 AND user_id=$2 AND event_type='triage_applied' AND entity_id=$3",
            tenant_id,
            user_id,
            str(paper_id),
        )

    assert paper_status == "deferred"
    assert decision_action == "defer"
    assert report_jobs == 0
    assert audit["quota_deferred"] == "true"

    async with harness.pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM quota_usage_log WHERE tenant_id=$1 AND user_id=$2 "
            "AND capability=$3 AND period_start=CURRENT_DATE",
            tenant_id,
            user_id,
            MANUAL_REPORT_QUOTA_CAPABILITY,
        )

    regenerate = await harness.core.post(
        "/v1/reports/generate",
        json={"paper_id": str(paper_id), "pipeline_version": _PIPELINE},
        headers=harness.auth_headers(user_id, idempotency_key="e2e-quota-regenerate-0001"),
    )
    assert regenerate.status_code == 202, regenerate.text
    job_id = UUID(regenerate.json()["job_id"])

    async with harness.pool.acquire() as conn:
        job = await conn.fetchrow(
            "SELECT status::text AS status, business_key FROM job_queue WHERE job_id=$1", job_id
        )

    assert job["status"] == "queued"
    assert job["business_key"] == f"report:{_PIPELINE}:{paper_id}"
