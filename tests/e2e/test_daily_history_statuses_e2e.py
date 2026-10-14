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
    assert payload["can_select"] is False
    assert payload["expires_at"] is not None
    assert all(item["decision_actor"] == "unknown" for item in payload["items"])

    by_status = {item["status"]: item for item in payload["items"]}
    for status in PAPER_STATUSES:
        item = by_status[status.upper()]
        assert item["triage_state"] == TRIAGE_STATE_BY_STATUS[status]
    assert all(item["triage_state"] for item in payload["items"])
    assert by_status["REPORT_FAILED"]["triage_state"] == "skipped"


@pytest.mark.asyncio
async def test_daily_history_preserves_list_decision_and_inactive_category(harness):
    """Riwayat membaca keputusan item dan kategori tawaran meskipun paper berubah kemudian."""
    from uuid import uuid4

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    local_date = date(2020, 1, 1)
    pairs = await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, local_date, ("2001.00001",),
    )
    paper_id, item_id = pairs[0]
    category_id, slot_id = uuid4(), uuid4()
    await harness.pool.execute(
        """INSERT INTO categories(id,tenant_id,user_id,name,archived_at)
           VALUES($1,$2,$3,'Information Retrieval',now())""",
        category_id, tenant_id, user_id,
    )
    await harness.pool.execute(
        """INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank,is_active)
           VALUES($1,$2,$3,$4,1,false)""",
        slot_id, tenant_id, user_id, category_id,
    )
    await harness.pool.execute(
        """UPDATE daily_list_items SET decision='selected',decision_actor='llm',
                  decided_at=now(),topic_slot_id=$1 WHERE id=$2""", slot_id, item_id,
    )
    await harness.pool.execute(
        """UPDATE papers SET decision='rejected',decision_actor='user',decided_at=now()
           WHERE id=$1""", paper_id,
    )
    headers = harness.auth_headers(user_id)
    response = await harness.core.get(f"/v1/daily-lists/{local_date}", headers=headers)
    assert response.status_code == 200
    daily = response.json()
    assert daily["can_select"] is False
    assert daily["items"][0]["decision"] == "selected"
    assert daily["items"][0]["decision_actor"] == "llm"
    assert daily["items"][0]["category_name"] == "Information Retrieval"
    current = await harness.core.get(f"/v1/papers/{paper_id}", headers=headers)
    assert current.json()["decision"] == "rejected"
    assert current.json()["decision_actor"] == "user"
