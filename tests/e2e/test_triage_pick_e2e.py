"""E2E pemilihan paper harian via triase: accept, reject, defer, undo, idempotensi."""

from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


async def _prepare(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool, tenant_id, user_id, personalization_config={"training_help": True}
    )
    pairs = await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, _today(), ("2601.00001", "2601.00002")
    )
    return tenant_id, user_id, pairs


def _triage_headers(harness, user_id, key: str) -> dict[str, str]:
    headers = harness.auth_headers(user_id, correlation_id=uuid4())
    headers["Idempotency-Key"] = key
    return headers


async def _triage(harness, user_id, paper_id, action: str, score: int, key: str):
    return await harness.core.post(
        f"/v1/papers/{paper_id}/triage",
        json={"action": action, "interest_score": score},
        headers=_triage_headers(harness, user_id, key),
    )


@pytest.mark.asyncio
async def test_accept_generates_report_and_updates_daily_item(harness):
    """Accept membuat report, menautkan keputusan, dan menandai item harian."""

    tenant_id, user_id, pairs = await _prepare(harness)
    paper_id, item_id = pairs[0]

    response = await _triage(harness, user_id, paper_id, "accept", 8, "triage-accept-0001")
    assert response.status_code == 200, response.text
    assert response.json()["action"] == "accept"

    await harness.drain()

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval("SELECT status::text FROM papers WHERE id=$1", paper_id)
        paper_decision = await conn.fetchrow("SELECT decision,decision_actor FROM papers WHERE id=$1", paper_id)
        report = await conn.fetchval("SELECT count(*) FROM reports WHERE paper_id=$1", paper_id)
        item_state = await conn.fetchval(
            "SELECT triage_state FROM daily_list_items WHERE id=$1", item_id
        )
        item_decision = await conn.fetchrow("SELECT decision,decision_actor FROM daily_list_items WHERE id=$1", item_id)
        linked = await conn.fetchval(
            "SELECT daily_list_item_id FROM triage_decisions WHERE paper_id=$1", paper_id
        )

    assert paper_status == "report_ready"
    assert (paper_decision["decision"], paper_decision["decision_actor"]) == ("selected", "user")
    assert (item_decision["decision"], item_decision["decision_actor"]) == ("selected", "user")
    assert report == 1
    assert item_state == "accepted"
    assert linked == item_id


@pytest.mark.asyncio
async def test_reject_creates_exclusion(harness):
    """Reject mengubah status paper, menambah exclusion, dan menandai item."""

    tenant_id, user_id, pairs = await _prepare(harness)
    paper_id, item_id = pairs[0]

    response = await _triage(harness, user_id, paper_id, "reject", 2, "triage-reject-0001")
    assert response.status_code == 200, response.text

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval("SELECT status::text FROM papers WHERE id=$1", paper_id)
        paper_decision = await conn.fetchrow("SELECT decision,decision_actor FROM papers WHERE id=$1", paper_id)
        exclusions = await conn.fetchval("SELECT count(*) FROM exclusions WHERE paper_id=$1", paper_id)
        item_state = await conn.fetchval(
            "SELECT triage_state FROM daily_list_items WHERE id=$1", item_id
        )
        item_decision = await conn.fetchrow("SELECT decision,decision_actor FROM daily_list_items WHERE id=$1", item_id)

    assert paper_status == "rejected"
    assert (paper_decision["decision"], paper_decision["decision_actor"]) == ("rejected", "user")
    assert (item_decision["decision"], item_decision["decision_actor"]) == ("rejected", "user")
    assert exclusions == 1
    assert item_state == "rejected"


@pytest.mark.asyncio
async def test_defer_marks_item_and_paper(harness):
    """Defer memindahkan paper ke halaman pending dan menandai item harian."""

    tenant_id, user_id, pairs = await _prepare(harness)
    paper_id, item_id = pairs[1]

    response = await _triage(harness, user_id, paper_id, "defer", 5, "triage-defer-0001")
    assert response.status_code == 200, response.text

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval("SELECT status::text FROM papers WHERE id=$1", paper_id)
        paper_decision = await conn.fetchrow("SELECT decision,decision_actor FROM papers WHERE id=$1", paper_id)
        item_state = await conn.fetchval(
            "SELECT triage_state FROM daily_list_items WHERE id=$1", item_id
        )
        item_decision = await conn.fetchrow("SELECT decision,decision_actor FROM daily_list_items WHERE id=$1", item_id)

    assert paper_status == "deferred"
    assert (paper_decision["decision"], paper_decision["decision_actor"]) == ("undecided", "unknown")
    assert (item_decision["decision"], item_decision["decision_actor"]) == ("undecided", "unknown")
    assert item_state == "deferred"


@pytest.mark.asyncio
async def test_undo_within_window_restores_item(harness):
    """Undo mengembalikan paper ke pending_triage dan item ke offered."""

    tenant_id, user_id, pairs = await _prepare(harness)
    paper_id, item_id = pairs[0]

    accepted = await _triage(harness, user_id, paper_id, "accept", 9, "triage-undo-0001")
    token = accepted.json()["undo_token"]

    undo = await harness.core.post(
        f"/v1/papers/{paper_id}/triage/undo",
        json={"undo_token": token},
        headers=harness.auth_headers(user_id),
    )
    assert undo.status_code == 204, undo.text

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval("SELECT status::text FROM papers WHERE id=$1", paper_id)
        paper_decision = await conn.fetchrow("SELECT decision,decision_actor,decided_at FROM papers WHERE id=$1", paper_id)
        item_state = await conn.fetchval(
            "SELECT triage_state FROM daily_list_items WHERE id=$1", item_id
        )
        item_decision = await conn.fetchrow("SELECT decision,decision_actor,decided_at FROM daily_list_items WHERE id=$1", item_id)

    assert paper_status == "pending_triage"
    assert (paper_decision["decision"], paper_decision["decision_actor"], paper_decision["decided_at"]) == ("undecided", "unknown", None)
    assert (item_decision["decision"], item_decision["decision_actor"], item_decision["decided_at"]) == ("undecided", "unknown", None)
    assert item_state == "offered"


@pytest.mark.asyncio
async def test_idempotent_triage_key_reuses_decision(harness):
    """Idempotency-Key yang sama tidak membuat keputusan ganda."""

    tenant_id, user_id, pairs = await _prepare(harness)
    paper_id, _ = pairs[0]

    first = await _triage(harness, user_id, paper_id, "defer", 6, "triage-idem-0001")
    second = await _triage(harness, user_id, paper_id, "defer", 6, "triage-idem-0001")

    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["version"] == second.json()["version"]

    async with harness.pool.acquire() as conn:
        decisions = await conn.fetchval(
            "SELECT count(*) FROM triage_decisions WHERE paper_id=$1", paper_id
        )

    assert decisions == 1
