"""durable inactivity selection tests against PostgreSQL."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from compute_worker.app import get_job_router
from compute_worker.integration.gemini_stage_transport import response_schema_for_v2
from compute_worker.domain.inactivity_generation import InactivitySelectionDecision, InactivitySelectionOutput
from compute_worker.domain.job import Job, JobStatus
from compute_worker.job_runner import validate_worker_runtime_configuration
from compute_worker.service.inactivity_generation import (
    AsyncpgInactivityRepository,
    InactivityGenerationService,
    InactivityGenerationStateError,
)
from compute_worker.service.inactivity_generation_handler import InactivityGenerationJobHandler
from compute_worker.service.gemini_route_router import INACTIVITY_STAGE_ROUTE_KEYS
from support_database import create_test_pool


FIXED_NOW = datetime(2026, 9, 1, 1, tzinfo=timezone.utc)  # 08:00 Asia/Jakarta


@pytest.fixture(autouse=True)
def _apply_migrations(run_migrations):
    """Menjamin skema PostgreSQL sudah termigrasi sebelum pengujian ketahanan inactivity."""

    return run_migrations


class RecordingSelector:
    def __init__(self, selected_count: int, selected_indexes: tuple[int, ...] | None = None) -> None:
        self.selected_count = selected_count
        self.selected_indexes = selected_indexes or tuple(range(selected_count))
        self.calls = 0
        self.signal_history: list[object] = []

    async def select(self, *, signals, candidates, **_kwargs):
        self.calls += 1
        self.signal_history = list(signals)
        return InactivitySelectionOutput(
            decisions=tuple(
                InactivitySelectionDecision(
                    paper_id=candidate.paper_id,
                    selected=index in self.selected_indexes,
                    rationale="cocok dengan tujuan riset" if index in self.selected_indexes else "dikembalikan ke antrean review",
                )
                for index, candidate in enumerate(candidates)
            )
        )


class OverlongRationaleSelector:
    """Pemilih uji yang menghasilkan rationale melebihi batas 280 karakter."""

    async def select(self, *, signals, candidates, **_kwargs):
        del signals
        return InactivitySelectionOutput(
            decisions=tuple(
                InactivitySelectionDecision(
                    paper_id=candidate.paper_id, selected=False, rationale="r" * 281
                )
                for candidate in candidates
            )
        )


def _job():
    return Job(
        job_id=uuid4(), tenant_id=uuid4(), user_id=uuid4(), job_type="inactivity_autonomous_generation",
        status=JobStatus.RUNNING, correlation_id=uuid4(), created_at=FIXED_NOW, updated_at=FIXED_NOW,
    )


async def _clean(pool):
    await pool.execute(
        """DO $$ DECLARE item record; BEGIN
             FOR item IN (SELECT tablename FROM pg_tables WHERE schemaname='cortex' AND tablename <> 'alembic_version') LOOP
               EXECUTE 'TRUNCATE TABLE cortex.' || quote_ident(item.tablename) || ' CASCADE';
             END LOOP;
           END $$;"""
    )


async def _seed(pool, job: Job, *, candidates: int = 2, plan_config: dict | None = None):
    previous_day = FIXED_NOW.date() - timedelta(days=1)
    await pool.execute(
        """INSERT INTO user_settings(id,tenant_id,user_id,timezone,fetch_time,notification_time,reminder_time,generation_config)
           VALUES($1,$2,$3,'Asia/Jakarta','08:00','09:00','10:00',$4::jsonb)""",
        uuid4(), job.tenant_id, job.user_id, json.dumps({"min_reports": 1, "max_reports": 4}),
    )
    await pool.execute(
        "INSERT INTO research_goals(id,tenant_id,user_id,goal_text,effective_from) VALUES($1,$2,$3,'goal',now())",
        uuid4(), job.tenant_id, job.user_id,
    )
    if plan_config is not None:
        await pool.execute(
            """INSERT INTO topic_plans(id,tenant_id,user_id,start_date,end_date,status,generation_config)
               VALUES($1,$2,$3,$4,$4,'active',$5::jsonb)""",
            uuid4(), job.tenant_id, job.user_id, previous_day, json.dumps(plan_config),
        )
    daily_list_id = uuid4()
    await pool.execute(
        "INSERT INTO daily_lists(id,tenant_id,user_id,local_date,status) VALUES($1,$2,$3,$4,'active')",
        daily_list_id, job.tenant_id, job.user_id, previous_day,
    )
    paper_ids = []
    for rank in range(1, candidates + 1):
        paper_id = uuid4()
        paper_ids.append(paper_id)
        await pool.execute(
            """INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,
                                    translation_status,published_at,status,abstract_hash)
               VALUES($1,$2,$3,$4,'v1',$5,'[]'::jsonb,$6,'translation_pending',$7,'offered',$8)""",
            paper_id, job.tenant_id, job.user_id, f"2608.1000{rank}", f"Paper {rank}",
            f"English abstract {rank}", FIXED_NOW, f"sha256:{rank:064x}",
        )
        await pool.execute(
            """INSERT INTO daily_list_items(id,tenant_id,user_id,daily_list_id,paper_id,rank,offered_at,triage_state)
               VALUES($1,$2,$3,$4,$5,$6,$7,'offered')""",
            uuid4(), job.tenant_id, job.user_id, daily_list_id, paper_id, rank, FIXED_NOW,
        )
    return previous_day, paper_ids


@pytest.mark.asyncio
async def test_zero_triage_is_idempotent_goal_only_and_notifies_once_after_terminal_reports():
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        _, paper_ids = await _seed(pool, job)
        selector = RecordingSelector(selected_count=1)
        service = InactivityGenerationService(repository=AsyncpgInactivityRepository(pool), selector=selector)

        first, duplicate = await asyncio.gather(
            service.generate(job, now=FIXED_NOW), service.generate(job, now=FIXED_NOW)
        )
        assert first.selected_count + duplicate.selected_count in {1, 0}  # one call owns publication
        assert selector.calls == 1
        assert selector.signal_history == []  # valid goal-only cold start
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'") == 1
        assert await pool.fetchval("SELECT count(*) FROM audit_log WHERE event_type IN ('inactivity_selected','inactivity_returned')") == 2
        assert await pool.fetchval("SELECT count(*) FROM papers WHERE id=$1 AND status='processing'", paper_ids[0]) == 1

        report_id = await pool.fetchval("SELECT job_id FROM job_queue WHERE job_type='report_generation_v2'")
        await pool.execute("UPDATE job_queue SET status='succeeded' WHERE job_id=$1", report_id)
        summary_job = job.model_copy(update={
            "job_type": "inactivity_summary",
            "payload_ref": await pool.fetchval("SELECT payload_ref FROM job_queue WHERE job_type='inactivity_summary'"),
        })
        repository = AsyncpgInactivityRepository(pool)
        assert await repository.persist_summary(summary_job) is True
        assert await repository.persist_summary(summary_job) is True
        assert await pool.fetchval("SELECT count(*) FROM notifications WHERE event_type='autonomous_summary_ready'") == 1
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_autonomous_report_uses_user_default_format():
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        _, paper_ids = await _seed(pool, job)
        await pool.execute(
            "UPDATE user_settings SET generation_config = generation_config || '{\"default_pipeline_version\": \"number_facts_v1\"}'::jsonb WHERE tenant_id=$1 AND user_id=$2",
            job.tenant_id, job.user_id,
        )
        selector = RecordingSelector(selected_count=1)
        await InactivityGenerationService(
            repository=AsyncpgInactivityRepository(pool), selector=selector
        ).generate(job, now=FIXED_NOW)
        key = await pool.fetchval(
            "SELECT business_key FROM job_queue WHERE job_type='report_generation_v2'"
        )
        assert key == f"report:number_facts_v1:{paper_ids[0]}"
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_prior_day_triage_skips_only_that_paper_and_untouched_papers_are_evaluated():
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        previous_day, papers = await _seed(pool, job)
        created_at = datetime.combine(previous_day, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=2)
        await pool.execute(
            """INSERT INTO triage_decisions(id,tenant_id,user_id,paper_id,action,created_at)
               VALUES($1,$2,$3,$4,'defer',$5)""",
            uuid4(), job.tenant_id, job.user_id, papers[0], created_at,
        )
        selector = RecordingSelector(selected_count=1)
        result = await InactivityGenerationService(
            repository=AsyncpgInactivityRepository(pool), selector=selector
        ).generate(job, now=FIXED_NOW)
        # Plan Langkah 5: skip-all diganti evaluasi per paper untouched.
        assert selector.calls == 1
        assert result.selected_count == 1
        assert await pool.fetchval("SELECT status FROM inactivity_generation_runs") == "selected"
        items = await pool.fetch("SELECT paper_id FROM inactivity_generation_items")
        assert {row["paper_id"] for row in items} == {papers[1]}
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'") == 1
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_plan_quota_and_rls_scope_are_enforced():
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        _, _ = await _seed(pool, job, candidates=3, plan_config={"min_reports": 2, "max_reports": 2})
        selector = RecordingSelector(selected_count=2, selected_indexes=(1, 2))
        result = await InactivityGenerationService(
            repository=AsyncpgInactivityRepository(pool), selector=selector
        ).generate(job, now=FIXED_NOW)
        assert result.selected_count == 2
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'") == 2
        rows = await pool.fetch(
            "SELECT selection_rank FROM inactivity_generation_items WHERE selected=true ORDER BY selection_rank"
        )
        assert [int(row["selection_rank"]) for row in rows] == [1, 2]

        other_user = uuid4()
        await pool.execute(
            """INSERT INTO inactivity_generation_runs(id,tenant_id,user_id,local_date,status)
               VALUES($1,$2,$3,$4,'empty')""", uuid4(), job.tenant_id, other_user, FIXED_NOW.date()
        )
        await pool.execute("DO $$ BEGIN CREATE ROLE f134_t10_rls NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$")
        await pool.execute("GRANT USAGE ON SCHEMA cortex, auth TO f134_t10_rls")
        await pool.execute("GRANT SELECT ON inactivity_generation_runs TO f134_t10_rls")
        async with pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute("SET LOCAL ROLE f134_t10_rls")
                await connection.execute("SELECT set_config('request.jwt.claims', $1, true)", json.dumps({"sub": str(job.user_id)}))
                assert await connection.fetchval("SELECT count(*) FROM inactivity_generation_runs") == 1
                await connection.execute("SELECT set_config('request.jwt.claims', $1, true)", json.dumps({"sub": str(other_user)}))
                assert await connection.fetchval("SELECT count(*) FROM inactivity_generation_runs") == 1
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_provider_quota_violation_publishes_no_jobs_or_audit():
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        await _seed(pool, job, candidates=3, plan_config={"min_reports": 1, "max_reports": 2})
        with pytest.raises(Exception, match="configured quota"):
            await InactivityGenerationService(
                repository=AsyncpgInactivityRepository(pool), selector=RecordingSelector(selected_count=3)
            ).generate(job, now=FIXED_NOW)
        assert await pool.fetchval("SELECT count(*) FROM job_queue") == 0
        assert await pool.fetchval("SELECT count(*) FROM audit_log") == 0
        assert await pool.fetchval("SELECT count(*) FROM inactivity_generation_runs") == 0
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_overlong_rationale_abandons_run_without_jobs_or_notifications():
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        await _seed(pool, job)
        with pytest.raises(InactivityGenerationStateError, match="inactivity selection payload is invalid"):
            await InactivityGenerationService(
                repository=AsyncpgInactivityRepository(pool), selector=OverlongRationaleSelector()
            ).generate(job, now=FIXED_NOW)
        assert await pool.fetchval("SELECT count(*) FROM inactivity_generation_runs") == 0
        assert await pool.fetchval("SELECT count(*) FROM inactivity_generation_items") == 0
        assert await pool.fetchval("SELECT count(*) FROM job_queue") == 0
        assert await pool.fetchval("SELECT count(*) FROM notifications") == 0
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_selector_over_hard_limit_is_rejected_and_run_is_abandoned():
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        await _seed(pool, job, candidates=5)
        with pytest.raises(InactivityGenerationStateError, match="hard limit of four"):
            await InactivityGenerationService(
                repository=AsyncpgInactivityRepository(pool), selector=RecordingSelector(selected_count=5)
            ).generate(job, now=FIXED_NOW)
        assert await pool.fetchval("SELECT count(*) FROM inactivity_generation_runs") == 0
        assert await pool.fetchval("SELECT count(*) FROM job_queue") == 0
        assert await pool.fetchval("SELECT count(*) FROM notifications") == 0
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_stale_running_run_is_taken_over_but_fresh_run_is_not():
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        target_date = FIXED_NOW.date() - timedelta(days=1)
        takeover_repo = AsyncpgInactivityRepository(pool, stale_after=timedelta(seconds=0))
        run_id, status, owns_run = await takeover_repo.begin(job, target_date)
        assert (status, owns_run) == ("running", True)

        # Simulasikan pemilik run yang berhenti; run basi boleh diambil alih instance lain.
        # stale_after=0 jatuh ke ambang default 30 menit, jadi run dibiarkan lebih tua dari itu.
        await pool.execute(
            "UPDATE inactivity_generation_runs SET updated_at = now() - interval '2 hours' WHERE id=$1",
            run_id,
        )
        taken_id, taken_status, taken_owns = await takeover_repo.begin(job, target_date)
        assert (taken_id, taken_status, taken_owns) == (run_id, "running", True)
        assert await pool.fetchval(
            "SELECT correlation_id FROM inactivity_generation_runs WHERE id=$1", run_id
        ) == job.correlation_id

        fresh_date = target_date - timedelta(days=1)
        fresh_id, _, fresh_owns = await AsyncpgInactivityRepository(pool).begin(job, fresh_date)
        assert fresh_owns is True
        again_id, again_status, again_owns = await AsyncpgInactivityRepository(pool).begin(job, fresh_date)
        assert (again_id, again_status, again_owns) == (fresh_id, "running", False)
    finally:
        await pool.close()


def test_inactivity_route_has_bounded_response_schema():
    assert INACTIVITY_STAGE_ROUTE_KEYS == {"inactivity_final_selection": "inactivity.final_selection"}
    schema = response_schema_for_v2("inactivity-final-selection@1.0")
    assert schema is not None
    assert schema["properties"]["decisions"]["type"] == "ARRAY"


def test_production_router_registers_inactivity_before_daily_fetch(monkeypatch):
    monkeypatch.setenv("WORKER_RUNTIME_MODE", "production")
    monkeypatch.setenv("WORKER_REPOSITORY_BINDING", "asyncpg-job-queue-daily-discovery,asyncpg-personalization-inference,asyncpg-v2-report-private-assets")
    monkeypatch.setenv("WORKER_ENABLED_CAPABILITIES", "daily-discovery,inactivity-autonomous-generation,personalization-inference,report-v2-private-assets")
    monkeypatch.setenv("PROVIDER_MODE", "gemini")
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-key")
    validate_worker_runtime_configuration()

    async def pool_provider():
        raise AssertionError("composition must not open a pool")

    router = get_job_router(pool_provider=pool_provider)
    assert list(router._handlers)[:3] == ["inactivity_autonomous_generation", "inactivity_summary", "daily_fetch"]
    assert "report_generation_v2" in router._handlers
    assert isinstance(router._handlers["inactivity_autonomous_generation"], InactivityGenerationJobHandler)


def test_local_router_also_registers_inactivity_handlers(monkeypatch):
    monkeypatch.setenv("WORKER_RUNTIME_MODE", "local")

    async def pool_provider():
        raise AssertionError("composition must not open a pool")

    router = get_job_router(pool_provider=pool_provider)
    assert "inactivity_autonomous_generation" in router._handlers
    assert "inactivity_summary" in router._handlers
    assert isinstance(router._handlers["inactivity_autonomous_generation"], InactivityGenerationJobHandler)


def test_resolve_target_date_from_payload_ref_or_fallback():
    from compute_worker.service.inactivity_generation import InactivityGenerationService

    service = InactivityGenerationService(repository=None, selector=None)
    job_with_payload = _job()
    # business_key and payload_ref hold the *scheduled execution date* (tomorrow),
    # which is offer_date + 1. resolve_target_date must subtract 1 to return the
    # actual daily-list offer date.
    scheduled_date = "2026-09-20"   # scheduled = 2026-09-20 → offer = 2026-09-19
    job_with_payload = Job(
        job_id=job_with_payload.id,
        tenant_id=job_with_payload.tenant_id,
        user_id=job_with_payload.user_id,
        job_type=job_with_payload.type,
        status=job_with_payload.status,
        payload_ref=f"postgres://inactivity_autonomous_generation/{scheduled_date}",
        business_key=f"inactivity_autonomous_generation:{scheduled_date}",
        correlation_id=job_with_payload.correlation_id,
        created_at=job_with_payload.created_at,
        updated_at=job_with_payload.updated_at,
    )
    resolved = service.resolve_target_date(job_with_payload)
    assert resolved == date(2026, 9, 19)  # scheduled 2026-09-20 minus 1 day = offer date

    # Fallback to prior local date when payload_ref has no date
    job_no_payload = _job()
    fallback = service.resolve_target_date(job_no_payload, now=FIXED_NOW)
    assert fallback == FIXED_NOW.date() - timedelta(days=1)


