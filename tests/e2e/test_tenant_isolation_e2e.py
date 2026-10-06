"""E2E isolasi tenant: report dan daftar harian tidak bocor lintas pengguna."""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")
_PIPELINE = "html_single_paper_v2"


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


async def _scope(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    return tenant_id, user_id


@pytest.mark.asyncio
async def test_report_is_not_readable_across_tenants(harness):
    """Report milik pengguna A tidak dapat dibaca pengguna B."""

    tenant_a, user_a = await _scope(harness)
    tenant_b, user_b = await _scope(harness)

    papers = await seed.seed_papers(
        harness.pool, tenant_a, user_a, ("2601.00051",), status="accepted"
    )
    submission = await harness.core.post(
        "/v1/reports/generate",
        json={"paper_id": str(papers[0]), "pipeline_version": _PIPELINE},
        headers=harness.auth_headers(user_a, idempotency_key="e2e-isolation-0001"),
    )
    assert submission.status_code == 202, submission.text
    await harness.drain()

    async with harness.pool.acquire() as conn:
        report_id = await conn.fetchval("SELECT id FROM reports WHERE paper_id=$1", papers[0])
    assert report_id is not None

    owner_read = await harness.core.get(
        f"/v1/reports/{report_id}", headers=harness.auth_headers(user_a)
    )
    assert owner_read.status_code == 200, owner_read.text

    intruder_read = await harness.core.get(
        f"/v1/reports/{report_id}", headers=harness.auth_headers(user_b)
    )
    assert intruder_read.status_code == 404, intruder_read.text

    intruder_list = await harness.core.get("/v1/reports", headers=harness.auth_headers(user_b))
    assert intruder_list.status_code == 200, intruder_list.text
    assert intruder_list.json()["items"] == []


@pytest.mark.asyncio
async def test_daily_list_is_scoped_per_tenant(harness):
    """Daftar harian pengguna A tidak terlihat oleh pengguna B pada tanggal sama."""

    tenant_a, user_a = await _scope(harness)
    tenant_b, user_b = await _scope(harness)
    local_date = _today()
    await seed.seed_offered_papers(
        harness.pool, tenant_a, user_a, local_date, ("2601.00052",)
    )

    owner_read = await harness.core.get(
        f"/v1/daily-lists/{local_date.isoformat()}", headers=harness.auth_headers(user_a)
    )
    assert owner_read.status_code == 200, owner_read.text
    assert len(owner_read.json()["items"]) == 1

    intruder_read = await harness.core.get(
        f"/v1/daily-lists/{local_date.isoformat()}", headers=harness.auth_headers(user_b)
    )
    assert intruder_read.status_code == 404, intruder_read.text


@pytest.mark.asyncio
async def test_missing_token_is_unauthorized(harness):
    """Permintaan tanpa token ditolak 401."""

    response = await harness.core.get("/v1/reports")
    assert response.status_code == 401, response.text
