from fastapi import FastAPI, Depends, HTTPException, Header, status
from contextlib import asynccontextmanager
from pydantic import BaseModel
import asyncpg
import os
import uuid

from compute_worker.repository.job_repository import WorkerJobRepository
from compute_worker.domain.router import JobRouter, JobHandler, JobContext
from compute_worker.service.lease_manager import LeaseManager
from compute_worker.domain.job import Job, JobOutcome

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    global _db_pool
    if _db_pool:
        await _db_pool.close()

app = FastAPI(title="Compute Worker", lifespan=lifespan)

# Dependency for DB connection pool
# In a real setup, we'd initialize the pool on startup and close it on shutdown.
_db_pool = None

async def get_db_pool():
    global _db_pool
    if _db_pool is None:
        db_url = os.getenv("DATABASE_URL")
        if not db_url:
            raise RuntimeError("DATABASE_URL environment variable is not set")
        _db_pool = await asyncpg.create_pool(db_url)
    return _db_pool

# Placeholder handler — digunakan sebelum ReportJobHandler terdaftar (S5-T02).
# Akan digantikan oleh ReportJobHandler di masa mendatang.
class DummyReportHandler(JobHandler):
    async def handle(self, job: Job, context: JobContext) -> JobOutcome:
        # Simulasi job berhasil untuk keperluan testing infrastruktur
        return JobOutcome.SUCCEEDED

def get_job_router() -> JobRouter:
    router = JobRouter()
    # Register handlers
    router.register("report_generation", DummyReportHandler())
    return router

async def get_lease_manager(pool=Depends(get_db_pool), router=Depends(get_job_router)):
    repo = WorkerJobRepository(pool)
    worker_id = os.getenv("WORKER_ID", str(uuid.uuid4()))
    return LeaseManager(repo, router, worker_id)

class WakeResponse(BaseModel):
    processed_count: int
    correlation_id: str

@app.post("/v1/internal/wake", response_model=WakeResponse, status_code=status.HTTP_202_ACCEPTED)
async def wake_worker(
    x_correlation_id: str = Header(default_factory=lambda: str(uuid.uuid4())),
    # In a real environment, we'd require a Bearer token and validate it.
    # authorization: str = Header(...)
    lease_manager: LeaseManager = Depends(get_lease_manager)
):
    """
    Wake endpoint to process a bounded number of jobs.
    This respects max_jobs and prevents infinite loops (HLD-012).
    """
    max_jobs = int(os.getenv("MAX_WAKE_JOBS", "5"))
    processed = await lease_manager.execute_bounded_loop(max_jobs=max_jobs)
    
    return WakeResponse(
        processed_count=processed,
        correlation_id=x_correlation_id
    )


