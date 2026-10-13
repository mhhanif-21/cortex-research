import pytest
import uuid
import asyncpg
from datetime import datetime, timezone, timedelta
from httpx import AsyncClient, ASGITransport

from compute_worker.app import app, get_db_pool, get_job_router
from compute_worker.domain.job import JobStatus, JobOutcome
from compute_worker.domain.router import JobRouter, JobHandler
from compute_worker.domain.job import Job

INTERNAL_TOKEN = "worker-test-internal-token-0123456789abcdef"


@pytest.fixture(autouse=True)
def internal_token(monkeypatch):
    """Menyediakan kredensial internal sah untuk seluruh pemanggilan wake di test."""

    monkeypatch.setenv("WORKER_INTERNAL_TOKEN", INTERNAL_TOKEN)


def _internal_headers(token: str = INTERNAL_TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# Helper to setup a job
async def setup_job(pool: asyncpg.Pool, status: str = 'queued', job_type: str = 'report_generation', next_attempt_at: datetime = None, lease_expires_at: datetime = None):
    job_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO job_queue 
            (job_id, tenant_id, user_id, job_type, status, next_attempt_at, lease_expires_at, priority, created_at, updated_at, version)
            VALUES ($1, $2, $3, $4, $5, $6, $7, 0, $8, $8, 1)
        """, job_id, tenant_id, user_id, job_type, status, next_attempt_at, lease_expires_at, now)
    return job_id

# Fake Handlers for Testing
class AlwaysSuccessHandler(JobHandler):
    async def handle(self, job: Job, context) -> JobOutcome:
        return JobOutcome.SUCCEEDED

class AlwaysFailsHandler(JobHandler):
    async def handle(self, job: Job, context) -> JobOutcome:
        return JobOutcome.FAILED

class ThrowingHandler(JobHandler):
    async def handle(self, job: Job, context) -> JobOutcome:
        raise RuntimeError("Something exploded")

@pytest.fixture
def test_router():
    router = JobRouter()
    router.register("test_success", AlwaysSuccessHandler())
    router.register("test_fail", AlwaysFailsHandler())
    router.register("test_throw", ThrowingHandler())
    return router

@pytest.fixture
def override_deps(db_pool, test_router):
    async def _override_get_db_pool():
        return db_pool
    
    def _override_get_job_router():
        return test_router
        
    app.dependency_overrides[get_db_pool] = _override_get_db_pool
    app.dependency_overrides[get_job_router] = _override_get_job_router
    yield
    app.dependency_overrides.clear()

@pytest.mark.asyncio
async def test_wake_with_no_job_exits_cleanly(override_deps, db_pool):
    """TC-001: wake with no job exits cleanly"""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/internal/wake", headers=_internal_headers())
        assert response.status_code == 202
        assert response.json()["processed_count"] == 0

@pytest.mark.asyncio
async def test_wake_rejects_missing_or_wrong_credentials(override_deps, db_pool):
    """TC-001b: wake menolak permintaan tanpa kredensial internal yang sah"""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        missing = await client.post("/v1/internal/wake")
        assert missing.status_code == 401
        wrong = await client.post("/v1/internal/wake", headers=_internal_headers("wrong-token"))
        assert wrong.status_code == 401

@pytest.mark.asyncio
async def test_wake_fails_closed_when_internal_token_unconfigured(override_deps, db_pool, monkeypatch):
    """TC-001c: wake gagal tertutup ketika token internal belum dikonfigurasi"""
    monkeypatch.delenv("WORKER_INTERNAL_TOKEN", raising=False)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/internal/wake", headers=_internal_headers())
        assert response.status_code == 503

@pytest.mark.asyncio
async def test_wake_respects_max_jobs(override_deps, db_pool, monkeypatch):
    """TC-002: wake respects max_jobs"""
    monkeypatch.setenv("MAX_WAKE_JOBS", "2")
    
    await setup_job(db_pool, status='queued', job_type='test_success')
    await setup_job(db_pool, status='queued', job_type='test_success')
    await setup_job(db_pool, status='queued', job_type='test_success')
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/internal/wake", headers=_internal_headers())
        assert response.status_code == 202
        assert response.json()["processed_count"] == 2
    
    async with db_pool.acquire() as conn:
        succeeded = await conn.fetchval("SELECT COUNT(*) FROM job_queue WHERE status = 'succeeded'")
        queued = await conn.fetchval("SELECT COUNT(*) FROM job_queue WHERE status = 'queued'")
        assert succeeded == 2
        assert queued == 1

@pytest.mark.asyncio
async def test_successful_handler_completes_job(override_deps, db_pool):
    """TC-003: successful handler completes job"""
    job_id = await setup_job(db_pool, status='queued', job_type='test_success')
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/internal/wake", headers=_internal_headers())
        assert response.status_code == 202
        assert response.json()["processed_count"] == 1
    
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT status FROM job_queue WHERE job_id = $1", job_id)
        assert row['status'] == 'succeeded'

@pytest.mark.asyncio
async def test_handler_failure_records_outcome(override_deps, db_pool):
    """TC-004: handler failure records failure outcome"""
    job_id = await setup_job(db_pool, status='queued', job_type='test_fail')
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/internal/wake", headers=_internal_headers())
        assert response.status_code == 202
        assert response.json()["processed_count"] == 1
    
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT status, error_reason FROM job_queue WHERE job_id = $1", job_id)
        assert row['status'] == 'failed'
        assert row['error_reason'] == 'Handler returned FAILED outcome'

@pytest.mark.asyncio
async def test_handler_exception_records_outcome(override_deps, db_pool):
    """TC-004 extra: handler exception records failure outcome"""
    job_id = await setup_job(db_pool, status='queued', job_type='test_throw')
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/internal/wake", headers=_internal_headers())
        assert response.status_code == 202
        assert response.json()["processed_count"] == 1 
    
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT status, error_reason FROM job_queue WHERE job_id = $1", job_id)
        assert row['status'] == 'failed'
    assert row['error_reason'] == 'worker_exception'
