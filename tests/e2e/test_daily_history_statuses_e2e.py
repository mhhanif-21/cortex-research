"""E2E riwayat daftar harian: seluruh status paper dimuat dengan triage_state terisi."""

from __future__ import annotations

from datetime import date

import pytest

from tests.e2e import seed

PAPER_STATUSES = (
    "discovered",
    "offered",
    "pending_triage",
    "accepted",
    "deferred",
    "rejected",
    "processing",
    "report_ready",
    "report_failed",
)

TRIAGE_STATE_BY_STATUS = {
    "discovered": "offered",
    "offered": "offered",
    "pending_triage": "offered",
    "accepted": "selected",
    "deferred": "skipped",
    "rejected": "skipped",
    "processing": "selected",
    "report_ready": "selected",
    "report_failed": "skipped",
}


@pytest.mark.asyncio
async def test_daily_list_loads_every_paper_status_with_triage_state(harness):
    """Seluruh status enum paper dapat dimuat; triage_state berasal dari item daftar harian."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    local_date = date(2026, 8, 30)
    arxiv_ids = tuple(
        f"2601.{index:05d}" for index in range(1, len(PAPER_STATUSES) + 1)
    )
    pairs = await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, local_date, arxiv_ids
    )
    assert len(pairs) == len(PAPER_STATUSES)

    async with harness.pool.acquire() as conn:
        for (paper_id, item_id), status in zip(pairs, PAPER_STATUSES):
            await conn.execute(
                "UPDATE papers SET status=$1::paper_status WHERE id=$2", status, paper_id
            )
            await conn.execute(
                "UPDATE daily_list_items SET triage_state=$1 WHERE id=$2",
                TRIAGE_STATE_BY_STATUS[status],
                item_id,
            )

    response = await harness.core.get(
        f"/v1/daily-lists/{local_date.isoformat()}",
        headers=harness.auth_headers(user_id),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert len(payload["items"]) == len(PAPER_STATUSES)

    by_status = {item["status"]: item for item in payload["items"]}
    for status in PAPER_STATUSES:
        item = by_status[status.upper()]
        assert item["triage_state"] == TRIAGE_STATE_BY_STATUS[status]
    assert all(item["triage_state"] for item in payload["items"])
    assert by_status["REPORT_FAILED"]["triage_state"] == "skipped"
