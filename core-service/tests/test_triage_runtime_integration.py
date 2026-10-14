"""PostgreSQL integration tests for durable triage transactions."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest
import pytest_asyncio

from contracts.api.v1.papers import TriageRequest
from core_service.domain.report_pipeline_asyncpg import AsyncpgReportPipelineRepository
from core_service.infrastructure.triage_runtime import AsyncpgTriageRepository, TriageConflictError, TriageUndoError


@pytest_asyncio.fixture
async def pool():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], min_size=1, max_size=4,
        server_settings=TEST_DATABASE_SERVER_SETTINGS,
    )
    try:
        await pool.execute("TRUNCATE TABLE job_queue, audit_log, training_examples, exclusions, triage_decisions, daily_list_items, daily_lists, papers RESTART IDENTITY CASCADE")
        yield pool
    finally:
        await pool.close()


async def _paper(pool, tenant, user, arxiv_id: str = "2608.00001"):
    paper = uuid4()
    await pool.execute("INSERT INTO papers (id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,published_at,status) VALUES ($1,$2,$3,$4,'v1','paper','[]'::jsonb,'abstract',now(),'pending_triage')", paper, tenant, user, arxiv_id)
    return paper


async def _daily_item(pool, tenant, user, paper):
    daily_list, item = uuid4(), uuid4()
    await pool.execute("INSERT INTO daily_lists (id,tenant_id,user_id,local_date,status) VALUES ($1,$2,$3,'2026-08-30','active')", daily_list, tenant, user)
    await pool.execute("INSERT INTO daily_list_items (id,tenant_id,user_id,daily_list_id,paper_id,rank,offered_at,triage_state) VALUES ($1,$2,$3,$4,$5,1,now(),'offered')", item, tenant, user, daily_list, paper)
    return item


@pytest.mark.asyncio
async def test_first_write_wins_append_only_and_proxy_job(pool):
    tenant, user = uuid4(), uuid4()
    paper = await _paper(pool, tenant, user)
    now = datetime(2026, 8, 30, tzinfo=timezone.utc)
    repo = AsyncpgTriageRepository(pool, str(uuid4()), now=lambda: now)
    first, second = await asyncio.gather(
        repo.apply(tenant_id=str(tenant), user_id=str(user), paper_id=str(paper), request=TriageRequest(action="reject"), idempotency_key="first", correlation_id=uuid4()),
        repo.apply(tenant_id=str(tenant), user_id=str(user), paper_id=str(paper), request=TriageRequest(action="defer"), idempotency_key="second", correlation_id=uuid4()),
        return_exceptions=True,
    )
    assert sum(isinstance(value, TriageConflictError) for value in (first, second)) == 1
    assert sum(not isinstance(value, Exception) for value in (first, second)) == 1
    assert await pool.fetchval("SELECT count(*) FROM triage_decisions") == 1
    winning_action = await pool.fetchval("SELECT action FROM triage_decisions")
    assert await pool.fetchval("SELECT count(*) FROM exclusions") == int(winning_action == "reject")
    assert await pool.fetchval("SELECT count(*) FROM training_examples") == 1
    assert await pool.fetchval("SELECT count(*) FROM audit_log WHERE event_type='triage_applied'") == 1
    assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='triage.proxy_interest_score'") == 1


@pytest.mark.asyncio
async def test_manual_score_undo_and_retained_audit_use_injected_clock(pool):
    tenant, user = uuid4(), uuid4()
    paper = await _paper(pool, tenant, user)
    await pool.execute("INSERT INTO user_settings (id,tenant_id,user_id,timezone,fetch_time,notification_time,personalization_config) VALUES ($1,$2,$3,'Asia/Jakarta','08:00','09:00','{\"training_help\": true}'::jsonb)", uuid4(), tenant, user)
    current = datetime(2026, 8, 30, tzinfo=timezone.utc)
    repo = AsyncpgTriageRepository(pool, str(uuid4()), now=lambda: current)
    result = await repo.apply(tenant_id=str(tenant), user_id=str(user), paper_id=str(paper), request=TriageRequest(action="defer", interest_score=8), idempotency_key="manual", correlation_id=uuid4())
    assert result.score_source == "manual" and result.interest_score == 8
    await repo.undo(tenant_id=str(tenant), user_id=str(user), paper_id=str(paper), undo_token=result.undo_token, correlation_id=uuid4())
    assert await pool.fetchval("SELECT status::text FROM papers WHERE id=$1", paper) == "pending_triage"
    await pool.execute("INSERT INTO audit_log (id,tenant_id,user_id,event_type,created_at,updated_at) VALUES ($1,$2,$3,'old',$4,$4)", uuid4(), tenant, user, current - timedelta(days=31))
    await repo.apply(tenant_id=str(tenant), user_id=str(user), paper_id=str(paper), request=TriageRequest(action="defer", interest_score=9), idempotency_key="again", correlation_id=uuid4())
    assert all(row["event_type"] != "old" for row in await repo.list_audit(tenant_id=str(tenant), user_id=str(user)))
    expired = AsyncpgTriageRepository(pool, str(uuid4()), now=lambda: current + timedelta(seconds=61))
    with pytest.raises(TriageUndoError):
        await expired.undo(tenant_id=str(tenant), user_id=str(user), paper_id=str(paper), undo_token=result.undo_token, correlation_id=uuid4())


@pytest.mark.asyncio
async def test_accept_enqueues_single_report_job_reused_by_submit(pool):
    tenant, user = uuid4(), uuid4()
    paper = await _paper(pool, tenant, user)
    now = datetime(2026, 8, 30, tzinfo=timezone.utc)
    triage = AsyncpgTriageRepository(pool, str(uuid4()), now=lambda: now)

    result = await triage.apply(
        tenant_id=str(tenant), user_id=str(user), paper_id=str(paper),
        request=TriageRequest(action="accept"), idempotency_key="accept-1", correlation_id=uuid4(),
    )

    assert result.action == "accept"
    decision = await pool.fetchrow("SELECT decision,decision_actor,decided_at FROM papers WHERE id=$1", paper)
    assert (decision["decision"], decision["decision_actor"], decision["decided_at"]) == ("selected", "user", now)
    jobs = await pool.fetch("SELECT job_id FROM job_queue WHERE job_type='report_generation_v2'")
    assert len(jobs) == 1
    assert await pool.fetchval("SELECT status::text FROM papers WHERE id=$1", paper) == "accepted"

    repo = AsyncpgReportPipelineRepository(pool)
    submission = await repo.submit(
        tenant_id=str(tenant), user_id=str(user), paper_id=paper,
        pipeline_version="html_single_paper_v2", idempotency_key="client-key-0000001",
        correlation_id=uuid4(),
    )

    assert submission.job_id == jobs[0]["job_id"]
    assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'") == 1


@pytest.mark.asyncio
async def test_accept_uses_user_default_report_format(pool):
    tenant, user = uuid4(), uuid4()
    paper = await _paper(pool, tenant, user)
    await pool.execute(
        "INSERT INTO user_settings (id,tenant_id,user_id,timezone,fetch_time,notification_time,reminder_time,generation_config,personalization_config) VALUES ($1,$2,$3,'Asia/Jakarta','08:00','09:00','10:00','{\"default_pipeline_version\": \"critical_review_v1\"}'::jsonb,'{}'::jsonb)",
        uuid4(), tenant, user,
    )
    now = datetime(2026, 8, 30, tzinfo=timezone.utc)
    triage = AsyncpgTriageRepository(pool, str(uuid4()), now=lambda: now)

    await triage.apply(
        tenant_id=str(tenant), user_id=str(user), paper_id=str(paper),
        request=TriageRequest(action="accept"), idempotency_key="accept-format", correlation_id=uuid4(),
    )

    key = await pool.fetchval(
        "SELECT business_key FROM job_queue WHERE job_type='report_generation_v2'"
    )
    assert key == f"report:critical_review_v1:{paper}"


@pytest.mark.asyncio
async def test_triage_updates_daily_item_state_links_decision_and_undo_resets(pool):
    tenant, user = uuid4(), uuid4()
    paper = await _paper(pool, tenant, user)
    item = await _daily_item(pool, tenant, user, paper)
    now = datetime(2026, 8, 30, tzinfo=timezone.utc)
    repo = AsyncpgTriageRepository(pool, str(uuid4()), now=lambda: now)

    result = await repo.apply(
        tenant_id=str(tenant), user_id=str(user), paper_id=str(paper),
        request=TriageRequest(action="accept"), idempotency_key="accept-item", correlation_id=uuid4(),
    )

    assert await pool.fetchval("SELECT triage_state FROM daily_list_items WHERE id=$1", item) == "accepted"
    item_decision = await pool.fetchrow("SELECT decision,decision_actor,decided_at FROM daily_list_items WHERE id=$1", item)
    assert (item_decision["decision"], item_decision["decision_actor"], item_decision["decided_at"]) == ("selected", "user", now)
    assert await pool.fetchval("SELECT daily_list_item_id FROM triage_decisions WHERE paper_id=$1", paper) == item
    assert await pool.fetchval("SELECT count(*) FROM daily_list_items WHERE triage_state='offered'") == 0

    await repo.undo(
        tenant_id=str(tenant), user_id=str(user), paper_id=str(paper),
        undo_token=result.undo_token, correlation_id=uuid4(),
    )

    assert await pool.fetchval("SELECT triage_state FROM daily_list_items WHERE id=$1", item) == "offered"
    item_decision = await pool.fetchrow("SELECT decision,decision_actor,decided_at FROM daily_list_items WHERE id=$1", item)
    assert (item_decision["decision"], item_decision["decision_actor"], item_decision["decided_at"]) == ("undecided", "unknown", None)
    paper_decision = await pool.fetchrow("SELECT decision,decision_actor,decided_at FROM papers WHERE id=$1", paper)
    assert (paper_decision["decision"], paper_decision["decision_actor"], paper_decision["decided_at"]) == ("undecided", "unknown", None)


@pytest.mark.asyncio
async def test_accept_defers_when_manual_daily_quota_is_exhausted(pool, monkeypatch):
    monkeypatch.setenv("MANUAL_REPORT_DAILY_QUOTA", "1")
    tenant, user = uuid4(), uuid4()
    paper = await _paper(pool, tenant, user)
    await pool.execute(
        """INSERT INTO quota_usage_log(id,tenant_id,user_id,capability,provider,period_start,units)
           VALUES($1,$2,$3,'manual-report-generation','gemini',CURRENT_DATE,1)""",
        uuid4(), tenant, user,
    )
    now = datetime(2026, 8, 30, tzinfo=timezone.utc)
    repo = AsyncpgTriageRepository(pool, str(uuid4()), now=lambda: now)

    result = await repo.apply(
        tenant_id=str(tenant), user_id=str(user), paper_id=str(paper),
        request=TriageRequest(action="accept"), idempotency_key="quota-accept", correlation_id=uuid4(),
    )

    assert result.action == "defer"
    assert await pool.fetchval("SELECT status::text FROM papers WHERE id=$1", paper) == "deferred"
    decision = await pool.fetchrow("SELECT decision,decision_actor FROM papers WHERE id=$1", paper)
    assert (decision["decision"], decision["decision_actor"]) == ("undecided", "unknown")
    assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'") == 0
    assert await pool.fetchval("SELECT count(*) FROM quota_usage_log WHERE capability='manual-report-generation'") == 1
    audit = await pool.fetchrow("SELECT metadata FROM audit_log WHERE event_type='triage_applied'")
    metadata = audit["metadata"] if isinstance(audit["metadata"], dict) else json.loads(audit["metadata"])
    assert metadata["quota_deferred"] is True


@pytest.mark.asyncio
async def test_manual_score_boundaries_persist_with_matching_action(pool):
    tenant, user = uuid4(), uuid4()
    await pool.execute(
        "INSERT INTO user_settings (id,tenant_id,user_id,timezone,fetch_time,notification_time,personalization_config) VALUES ($1,$2,$3,'Asia/Jakarta','08:00','09:00','{\"training_help\": true}'::jsonb)",
        uuid4(), tenant, user,
    )
    now = datetime(2026, 8, 30, tzinfo=timezone.utc)
    repo = AsyncpgTriageRepository(pool, str(uuid4()), now=lambda: now)
    cases = ((1, "reject"), (6, "reject"), (7, "accept"), (10, "defer"))

    for index, (score, action) in enumerate(cases, start=1):
        paper = await _paper(pool, tenant, user, arxiv_id=f"2608.1000{index}")
        result = await repo.apply(
            tenant_id=str(tenant), user_id=str(user), paper_id=str(paper),
            request=TriageRequest(action=action, interest_score=score),
            idempotency_key=f"boundary-score-{score}", correlation_id=uuid4(),
        )

        assert result.action == action
        assert result.interest_score == score
        assert result.score_source == "manual"
        stored = await pool.fetchrow(
            "SELECT action, interest_score, score_source FROM triage_decisions WHERE paper_id=$1", paper
        )
        assert (stored["action"], stored["interest_score"], stored["score_source"]) == (action, score, "manual")
