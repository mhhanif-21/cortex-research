import pytest
import uuid
from datetime import datetime, timedelta, timezone
import asyncpg
import asyncio

from compute_worker.domain.job import JobStatus, JobOutcome
from compute_worker.repository.job_repository import WorkerJobRepository

@pytest.fixture
def repo(db_pool):
    return WorkerJobRepository(db_pool)

async def setup_job(
    pool: asyncpg.Pool,
    status: str = 'queued',
    next_attempt_at: datetime = None,
    lease_expires_at: datetime = None,
    attempt_count: int = 0,
    attempt_started_at: datetime = None,
    job_type: str = 'report_generation',
    business_key: str = None,
    tenant_id: uuid.UUID = None,
    user_id: uuid.UUID = None,
):
    job_id = uuid.uuid4()
    tenant_id = tenant_id or uuid.uuid4()
    user_id = user_id or uuid.uuid4()
    now = datetime.now(timezone.utc)
    if status == "running" and lease_expires_at is None:
        lease_expires_at = now + timedelta(minutes=35)
    
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO job_queue 
            (job_id, tenant_id, user_id, job_type, business_key, status, next_attempt_at, lease_expires_at, priority, created_at, updated_at, version, attempt_count)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 0, $9, $9, 1, $10)
        """, job_id, tenant_id, user_id, job_type, business_key, status, next_attempt_at, lease_expires_at, now, attempt_count)
        if status == "running":
            await conn.execute("UPDATE job_queue SET lease_owner='fixture-owner' WHERE job_id=$1", job_id)
        if attempt_count:
            started_at = attempt_started_at or now
            for attempt_number in range(1, attempt_count + 1):
                is_current = attempt_number == attempt_count and status == "running"
                await conn.execute(
                    """
                    INSERT INTO job_attempts
                        (id, job_id, attempt_number, started_at, finished_at, status,
                         created_at, updated_at)
                    VALUES ($1, $2, $3, $4, $5, $6::job_status, $7, $7)
                    """,
                    uuid.uuid4(),
                    job_id,
                    attempt_number,
                    started_at,
                    None if is_current else started_at + timedelta(minutes=1),
                    "running" if is_current else "failed",
                    now,
                )
    return job_id

@pytest.mark.asyncio
async def test_claim_gets_one_queued_job(repo, db_pool):
    """TC-001: claim gets one queued job"""
    job_id = await setup_job(db_pool, status='queued')
    
    now = datetime.now(timezone.utc)
    worker_id = "worker-1"
    
    job = await repo.claim_next(worker_id, now)
    
    assert job is not None
    assert job.id == job_id
    assert job.status == JobStatus.RUNNING
    assert job.lease_owner == worker_id
    assert job.lease_expires_at is not None
    assert job.heartbeat_at == now
    assert job.attempt_count == 1

    async with db_pool.acquire() as conn:
        attempt = await conn.fetchrow(
            "SELECT attempt_number, status FROM job_attempts WHERE job_id = $1",
            job_id,
        )
    assert attempt["attempt_number"] == 1
    assert attempt["status"] == "running"

@pytest.mark.asyncio
async def test_concurrent_claim_does_not_duplicate(repo, db_pool):
    """TC-002: concurrent claim does not duplicate"""
    job_id = await setup_job(db_pool, status='queued')
    now = datetime.now(timezone.utc)
    
    async def claim_task(worker_id):
        # We need a separate connection pool instance or separate repo instances
        # But we can just use the same repo, which uses a connection pool.
        return await repo.claim_next(worker_id, now)
        
    results = await asyncio.gather(
        claim_task("worker-1"),
        claim_task("worker-2"),
        claim_task("worker-3")
    )
    
    # Only one should succeed
    successful_claims = [r for r in results if r is not None]
    assert len(successful_claims) == 1
    assert successful_claims[0].id == job_id

@pytest.mark.asyncio
async def test_heartbeat_renews_owned_lease(repo, db_pool):
    """TC-003: heartbeat renews owned lease"""
    now = datetime.now(timezone.utc)
    job_id = await setup_job(db_pool)
    job = await repo.claim_next("worker-1", now)
    
    until = now + timedelta(minutes=35)
    assert await repo.renew_lease(job, until)
    
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT heartbeat_at, lease_expires_at FROM job_queue WHERE job_id = $1", job_id)
        assert row['lease_expires_at'] == until

@pytest.mark.asyncio
async def test_expired_lease_reclaimed(repo, db_pool):
    """TC-004: expired lease reclaimed"""
    now = datetime.now(timezone.utc)
    job_id_expired = await setup_job(db_pool, status='running', lease_expires_at=now - timedelta(minutes=5))
    job_id_active = await setup_job(db_pool, status='running', lease_expires_at=now + timedelta(minutes=5))
    
    reclaimed_count = await repo.reclaim_expired(now)
    
    assert reclaimed_count == 1
    
    async with db_pool.acquire() as conn:
        row_exp = await conn.fetchrow("SELECT status, lease_owner FROM job_queue WHERE job_id = $1", job_id_expired)
        assert row_exp['status'] == 'retryable'
        assert row_exp['lease_owner'] is None
        
        row_act = await conn.fetchrow("SELECT status FROM job_queue WHERE job_id = $1", job_id_active)
        assert row_act['status'] == 'running'

@pytest.mark.asyncio
async def test_expired_lease_reclaimed_with_max_attempts(repo, db_pool):
    """TC-006: expired lease with max attempts reclaimed as failed"""
    now = datetime.now(timezone.utc)
    # Attempt count is 3, which is the limit
    job_id_max = await setup_job(db_pool, status='running', lease_expires_at=now - timedelta(minutes=5), attempt_count=3)
    
    reclaimed_count = await repo.reclaim_expired(now)
    assert reclaimed_count == 1
    
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT status, error_reason, lease_owner FROM job_queue WHERE job_id = $1", job_id_max)
        assert row['status'] == 'failed'
        assert row['error_reason'] == 'Max attempts exceeded due to lease expiration'
        assert row['lease_owner'] is None

@pytest.mark.asyncio
async def test_completion_writes_terminal_state_atomically(repo, db_pool):
    """TC-005: completion writes terminal state atomically"""
    job_id = await setup_job(db_pool, status='running')
    now = datetime.now(timezone.utc)
    
    # We need a Job object
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM job_queue WHERE job_id = $1", job_id)
        job = repo._map_to_job(row)
        
    await repo.complete_atomically(job, JobOutcome.FAILED, "Timeout")
    
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT status, error_reason FROM job_queue WHERE job_id = $1", job_id)
        assert row['status'] == 'failed'
        assert row['error_reason'] == "Timeout"
        
        event = await conn.fetchrow("SELECT event_type, payload FROM job_events WHERE job_id = $1", job_id)
        assert event is not None
        assert event['event_type'] == 'job_failed'
        
        import json
        payload = json.loads(event['payload'])
        assert payload['outcome'] == 'failed'
        assert payload['error_reason'] == 'Timeout'


async def setup_paper(pool: asyncpg.Pool, status: str, tenant_id: uuid.UUID, user_id: uuid.UUID) -> uuid.UUID:
    paper_id = uuid.uuid4()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO papers (id, tenant_id, user_id, arxiv_id, source_revision, title, authors, abstract_en, published_at, status)
            VALUES ($1, $2, $3, '2608.00001', 'v1', 'paper', '[]'::jsonb, 'abstract', now(), $4::paper_status)
            """,
            paper_id,
            tenant_id,
            user_id,
            status,
        )
    return paper_id


async def _paper_status(pool: asyncpg.Pool, paper_id: uuid.UUID) -> str:
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT status::text FROM papers WHERE id = $1", paper_id)


@pytest.mark.asyncio
async def test_claim_report_job_transitions_accepted_paper(repo, db_pool):
    """TC-007: report v2 claim moves an accepted paper to processing"""
    tenant_id, user_id = uuid.uuid4(), uuid.uuid4()
    paper_id = await setup_paper(db_pool, 'accepted', tenant_id, user_id)
    await setup_job(
        db_pool, status='queued', job_type='report_generation_v2',
        business_key=f"report:html_single_paper_v2:{paper_id}",
        tenant_id=tenant_id, user_id=user_id,
    )

    job = await repo.claim_next("worker-1", datetime.now(timezone.utc))

    assert job is not None
    assert await _paper_status(db_pool, paper_id) == 'processing'


@pytest.mark.asyncio
async def test_claim_report_job_transitions_report_failed_paper(repo, db_pool):
    """TC-008: report v2 claim moves a report_failed paper to processing"""
    tenant_id, user_id = uuid.uuid4(), uuid.uuid4()
    paper_id = await setup_paper(db_pool, 'report_failed', tenant_id, user_id)
    await setup_job(
        db_pool, status='queued', job_type='report_generation_v2',
        business_key=f"report:html_single_paper_v2:{paper_id}",
        tenant_id=tenant_id, user_id=user_id,
    )

    await repo.claim_next("worker-1", datetime.now(timezone.utc))

    assert await _paper_status(db_pool, paper_id) == 'processing'


@pytest.mark.asyncio
async def test_claim_non_report_job_leaves_paper_status(repo, db_pool):
    """TC-009: claiming a non report job does not touch paper status"""
    tenant_id, user_id = uuid.uuid4(), uuid.uuid4()
    paper_id = await setup_paper(db_pool, 'accepted', tenant_id, user_id)
    await setup_job(
        db_pool, status='queued', job_type='translation_batch',
        business_key=f"report:html_single_paper_v2:{paper_id}",
        tenant_id=tenant_id, user_id=user_id,
    )

    await repo.claim_next("worker-1", datetime.now(timezone.utc))

    assert await _paper_status(db_pool, paper_id) == 'accepted'


@pytest.mark.asyncio
async def test_claim_report_job_keeps_processing_paper(repo, db_pool):
    """TC-010: a processing paper stays processing after report claim"""
    tenant_id, user_id = uuid.uuid4(), uuid.uuid4()
    paper_id = await setup_paper(db_pool, 'processing', tenant_id, user_id)
    await setup_job(
        db_pool, status='queued', job_type='report_generation_v2',
        business_key=f"report:html_single_paper_v2:{paper_id}",
        tenant_id=tenant_id, user_id=user_id,
    )

    await repo.claim_next("worker-1", datetime.now(timezone.utc))

    assert await _paper_status(db_pool, paper_id) == 'processing'
