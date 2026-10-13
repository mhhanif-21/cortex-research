"""Bukti handler job triage.proxy_interest_score dan skor proxy deterministik."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import asyncpg
import pytest

from compute_worker.app import get_job_router
from compute_worker.domain.job import Job, JobOutcome, JobStatus
from compute_worker.domain.router import JobContext
from compute_worker.service.personalization_scoring_service import (
    PROXY_ACCEPT_DEFER_RANGE,
    PROXY_REJECT_RANGE,
    ProxyInterestScoreJobHandler,
    ProxyScoreError,
    proxy_interest_score,
)


NOW = datetime(2026, 10, 9, 3, 0, tzinfo=timezone.utc)


def _job(*, tenant_id, user_id, payload: dict[str, object]) -> Job:
    return Job(
        job_id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="triage.proxy_interest_score",
        status=JobStatus.RUNNING,
        payload_ref=json.dumps(payload),
        correlation_id=uuid4(),
        created_at=NOW,
        updated_at=NOW,
    )


def _context() -> JobContext:
    return JobContext(worker_id="proxy-test", correlation_id=uuid4(), deadline=NOW + timedelta(minutes=5))


def test_proxy_interest_score_respects_range_boundaries() -> None:
    """Nilai batas 1, 6, 7, dan 10 dipertahankan tepat pada rentang tunggal."""

    for bound in (1, 6, 7, 10):
        assert proxy_interest_score(decision_id=str(uuid4()), score_range=[bound, bound]) == bound

    for _ in range(20):
        reject_score = proxy_interest_score(decision_id=str(uuid4()), score_range=list(PROXY_REJECT_RANGE))
        accept_score = proxy_interest_score(decision_id=str(uuid4()), score_range=list(PROXY_ACCEPT_DEFER_RANGE))
        assert 1 <= reject_score <= 6
        assert 7 <= accept_score <= 10


def test_proxy_interest_score_is_deterministic_and_validated() -> None:
    """Skor yang sama dihasilkan untuk payload yang sama dan rentang tidak valid ditolak."""

    decision_id = str(uuid4())
    first = proxy_interest_score(decision_id=decision_id, score_range=[1, 6])
    assert first == proxy_interest_score(decision_id=decision_id, score_range=[1, 6])
    with pytest.raises(ProxyScoreError):
        proxy_interest_score(decision_id=decision_id, score_range=[6, 1])
    with pytest.raises(ProxyScoreError):
        proxy_interest_score(decision_id=decision_id, score_range=[0, 5])
    with pytest.raises(ProxyScoreError):
        proxy_interest_score(decision_id=decision_id, score_range=[7, 11])
    with pytest.raises(ProxyScoreError):
        proxy_interest_score(decision_id=decision_id, score_range=[7])
    with pytest.raises(ProxyScoreError):
        proxy_interest_score(decision_id=decision_id, score_range=["a", "b"])


def test_proxy_handler_is_registered_on_local_and_production_routers(monkeypatch) -> None:
    """Handler proxy terdaftar pada router lokal maupun komposisi produksi."""

    async def pool_provider():
        raise AssertionError("registration must not open a pool")

    monkeypatch.setenv("WORKER_RUNTIME_MODE", "local")
    local_router = get_job_router(pool_provider=pool_provider)
    assert isinstance(local_router._handlers["triage.proxy_interest_score"], ProxyInterestScoreJobHandler)

    monkeypatch.setenv("WORKER_RUNTIME_MODE", "production")
    monkeypatch.setenv(
        "WORKER_REPOSITORY_BINDING",
        "asyncpg-job-queue-daily-discovery,asyncpg-personalization-inference,asyncpg-v2-report-private-assets",
    )
    monkeypatch.setenv(
        "WORKER_ENABLED_CAPABILITIES",
        "daily-discovery,inactivity-autonomous-generation,personalization-inference,report-v2-private-assets",
    )
    monkeypatch.setenv("PROVIDER_MODE", "gemini")
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-key")
    production_router = get_job_router(pool_provider=pool_provider)
    assert isinstance(production_router._handlers["triage.proxy_interest_score"], ProxyInterestScoreJobHandler)


async def _seed_decision(pool: asyncpg.Pool, *, action: str, score_range: list[int]):
    tenant_id, user_id, paper_id, decision_id = uuid4(), uuid4(), uuid4(), uuid4()
    await pool.execute(
        """
        INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,published_at,status)
        VALUES($1,$2,$3,'2610.00001','v1','Proxy paper','[]'::jsonb,'Original English abstract',now(),'pending_triage')
        """,
        paper_id,
        tenant_id,
        user_id,
    )
    await pool.execute(
        """
        INSERT INTO triage_decisions(id,tenant_id,user_id,paper_id,action,interest_score,score_source,
                                     client_mutation_id,created_at,updated_at,version)
        VALUES($1,$2,$3,$4,$5,NULL,'proxy_pending',$6,now(),now(),1)
        """,
        decision_id,
        tenant_id,
        user_id,
        paper_id,
        action,
        f"mutation-{decision_id}",
    )
    await pool.execute(
        """
        INSERT INTO training_examples(id,tenant_id,user_id,paper_revision_id,interest_score,label_source,
                                      label_definition_version,created_at,updated_at,version)
        VALUES($1,$2,$3,$4,NULL,'proxy_pending','f134-t05',now(),now(),1)
        """,
        uuid4(),
        tenant_id,
        user_id,
        str(paper_id),
    )
    job = _job(
        tenant_id=tenant_id,
        user_id=user_id,
        payload={"decision_id": str(decision_id), "score_range": score_range},
    )
    return job, paper_id, decision_id


@pytest.mark.asyncio
async def test_reject_proxy_job_writes_score_range_and_source(db_pool) -> None:
    """Job reject mengisi skor 1-6 pada training_examples dan triage_decisions."""

    job, paper_id, decision_id = await _seed_decision(db_pool, action="reject", score_range=[1, 6])
    handler = ProxyInterestScoreJobHandler(lambda: _resolved(db_pool))

    result = await handler.handle(job, _context())

    assert result.outcome == JobOutcome.SUCCEEDED
    score = result.metrics["interest_score"]
    assert 1 <= score <= 6
    assert await db_pool.fetchval(
        "SELECT interest_score FROM training_examples WHERE paper_revision_id=$1", str(paper_id)
    ) == score
    assert await db_pool.fetchval(
        "SELECT label_source FROM training_examples WHERE paper_revision_id=$1", str(paper_id)
    ) == "llm_proxy"
    row = await db_pool.fetchrow(
        "SELECT interest_score, score_source FROM triage_decisions WHERE id=$1", decision_id
    )
    assert row["interest_score"] == score
    assert row["score_source"] == "llm_proxy"
    assert await db_pool.fetchval(
        "SELECT count(*) FROM audit_log WHERE event_type='triage_proxy_score_assigned' AND entity_id=$1",
        str(decision_id),
    ) == 1

    retry = await handler.handle(job, _context())
    assert retry.outcome == JobOutcome.SUCCEEDED
    assert await db_pool.fetchval("SELECT count(*) FROM audit_log WHERE event_type='triage_proxy_score_assigned'") == 1


@pytest.mark.asyncio
async def test_accept_proxy_job_writes_score_range_and_handles_mismatch(db_pool) -> None:
    """Job accept mengisi skor 7-10 dan rentang yang tidak selaras gagal terminal."""

    job, paper_id, _ = await _seed_decision(db_pool, action="accept", score_range=[7, 10])
    handler = ProxyInterestScoreJobHandler(lambda: _resolved(db_pool))
    result = await handler.handle(job, _context())
    assert result.outcome == JobOutcome.SUCCEEDED
    assert 7 <= result.metrics["interest_score"] <= 10

    mismatch_job, mismatch_paper, _ = await _seed_decision(db_pool, action="accept", score_range=[1, 6])
    failed = await handler.handle(mismatch_job, _context())
    assert failed.outcome == JobOutcome.FAILED
    assert await db_pool.fetchval(
        "SELECT interest_score FROM training_examples WHERE paper_revision_id=$1", str(mismatch_paper)
    ) is None


@pytest.mark.asyncio
async def test_proxy_job_with_missing_decision_fails_terminal(db_pool) -> None:
    """Payload tanpa baris triage_decisions tidak menulis apa pun."""

    job = _job(tenant_id=uuid4(), user_id=uuid4(), payload={"decision_id": str(uuid4()), "score_range": [1, 6]})
    handler = ProxyInterestScoreJobHandler(lambda: _resolved(db_pool))
    result = await handler.handle(job, _context())
    assert result.outcome == JobOutcome.FAILED
    assert result.failure_code == "proxy_score_decision_missing"


async def _resolved(pool: asyncpg.Pool) -> asyncpg.Pool:
    return pool
