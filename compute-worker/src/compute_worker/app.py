"""Factory aplikasi FastAPI compute worker dan registrasi rute pekerjaan."""

import asyncio
from contextlib import asynccontextmanager
import hmac
import os
import uuid

from fastapi import FastAPI, Depends, HTTPException, Header, status
from pydantic import BaseModel

from compute_worker.domain.router import JobRouter
from compute_worker.repository.job_repository import WorkerJobRepository
from compute_worker.repository.database_pool import create_worker_pool
from compute_worker.service.lease_manager import LeaseManager
from compute_worker.service.handler_registry import build_job_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Mengelola siklus hidup aplikasi dan menutup pool database saat shutdown."""
    global _db_pool
    try:
        yield
    finally:
        async with _db_pool_lock:
            pool = _db_pool
            _db_pool = None
        if pool is not None:
            await pool.close()

app = FastAPI(title="Compute Worker", lifespan=lifespan)

_db_pool = None
_db_pool_lock = asyncio.Lock()

async def get_db_pool():
    """Menyediakan pool koneksi database bersama untuk worker, membuatnya bila belum ada."""
    global _db_pool
    if _db_pool is None:
        async with _db_pool_lock:
            # Pemeriksaan ulang mencegah permintaan paralel membuat pool kedua.
            if _db_pool is None:
                db_url = os.getenv("DATABASE_URL")
                if not db_url:
                    raise RuntimeError("DATABASE_URL environment variable is not set")
                _db_pool = await create_worker_pool(db_url)
    return _db_pool


async def _default_pool_provider():
    """Menyediakan pool aplikasi secara malas kepada handler yang membutuhkannya."""

    return await get_db_pool()


def get_job_router(pool_provider=None, worker_id: str | None = None) -> JobRouter:
    """Membangun router dengan provider pool malas dan registrasi handler tunggal."""
    if pool_provider is None:
        pool_provider = _default_pool_provider
    runtime_mode = os.getenv("WORKER_RUNTIME_MODE", "local").strip().casefold()
    return build_job_router(pool_provider, worker_id=worker_id, runtime_mode=runtime_mode)

async def get_lease_manager(pool=Depends(get_db_pool), router=Depends(get_job_router)):
    """Membangun lease manager dengan repository job worker dan router yang terdaftar."""
    repo = WorkerJobRepository(pool)
    worker_id = os.getenv("WORKER_ID", "").strip() or "worker-runtime"
    return LeaseManager(
        repo,
        router,
        worker_id,
        report_notifier=getattr(router, "report_notifier", None),
    )

class WakeResponse(BaseModel):
    """Respons endpoint wake yang memuat jumlah job terproses dan correlation id."""
    processed_count: int
    correlation_id: str


def _required_internal_token() -> str:
    """Membaca token internal worker dari environment dan gagal tertutup bila kosong."""

    token = os.getenv("WORKER_INTERNAL_TOKEN", "").strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Worker internal authentication is not configured",
        )
    return token


async def require_internal_auth(
    authorization: str | None = Header(None),
) -> None:
    """Menolak wake tanpa bearer token internal yang cocok secara konstan."""

    expected = _required_internal_token()
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid internal authorization header",
        )
    presented = authorization.split(" ", 1)[1].strip()
    if not presented or not hmac.compare_digest(presented, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal credentials",
        )


@app.post("/v1/internal/wake", response_model=WakeResponse, status_code=status.HTTP_202_ACCEPTED)
async def wake_worker(
    x_correlation_id: str = Header(default_factory=lambda: str(uuid.uuid4())),
    _auth: None = Depends(require_internal_auth),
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


