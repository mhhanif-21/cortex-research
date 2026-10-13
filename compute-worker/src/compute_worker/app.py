"""Factory aplikasi FastAPI compute worker dan registrasi rute pekerjaan."""

from fastapi import FastAPI, Depends, HTTPException, Header, status
from contextlib import asynccontextmanager
from pydantic import BaseModel
import asyncpg
import hmac
import os
import uuid

from compute_worker.repository.job_repository import WorkerJobRepository
from compute_worker.domain.router import JobRouter
from compute_worker.service.lease_manager import LeaseManager
from compute_worker.adapters.gemini_provider import GeminiAdapter
from compute_worker.service.llm_call_logging import LlmCallLogger, LoggedReportGenerationPort
from compute_worker.service.report_state_graph import RealReportJobHandler, ReportStateGraph
from compute_worker.service.report_source_resolver import PrivateReportSourceResolver
from compute_worker.service.v2_report_handler import (
    V2ReportFailureNotifier,
    V2ReportJobHandler,
)
from compute_worker.service.arxiv_daily_counter import ArxivDailyCountJobHandler

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Mengelola siklus hidup aplikasi dan menutup pool database saat shutdown."""
    yield
    global _db_pool
    if _db_pool:
        await _db_pool.close()

app = FastAPI(title="Compute Worker", lifespan=lifespan)

# Dependency for DB connection pool
# In a real setup, we'd initialize the pool on startup and close it on shutdown.
_db_pool = None

async def get_db_pool():
    """Menyediakan pool koneksi database bersama untuk worker, membuatnya bila belum ada."""
    global _db_pool
    if _db_pool is None:
        db_url = os.getenv("DATABASE_URL")
        if not db_url:
            raise RuntimeError("DATABASE_URL environment variable is not set")
        _db_pool = await asyncpg.create_pool(db_url, min_size=1, max_size=2)
    return _db_pool

def get_job_router(pool_provider=None, worker_id: str | None = None) -> JobRouter:
    """Build the legacy route plus the isolated v2 report route.

    ``pool_provider`` is lazy so FastAPI dependency construction does not open
    a second pool.  The bounded Job runner passes its already-open pool.
    """

    router = JobRouter()
    if os.getenv("WORKER_RUNTIME_MODE", "local").strip().casefold() == "production":
        from compute_worker.service.daily_discovery_handler import DailyDiscoveryJobHandler
        from compute_worker.service.daily_reminder_handler import DailyReminderJobHandler
        from compute_worker.service.inactivity_generation_handler import InactivityGenerationJobHandler
        from compute_worker.service.translation_handler import TranslationJobHandler

        if pool_provider is None:
            async def pool_provider():
                return await get_db_pool()
        from compute_worker.service.personalization_scoring_service import (
            ProxyInterestScoreJobHandler,
        )
        from compute_worker.service.personalization_training_handler import (
            PersonalizationTrainingJobHandler,
        )

        inactivity_handler = InactivityGenerationJobHandler(pool_provider)
        daily_handler = DailyDiscoveryJobHandler(pool_provider)
        reminder_handler = DailyReminderJobHandler(pool_provider)
        translation_handler = TranslationJobHandler(pool_provider)
        router.register("inactivity_autonomous_generation", inactivity_handler)
        router.register("inactivity_summary", inactivity_handler)
        router.register("daily_fetch", daily_handler)
        router.register("rank_candidates", daily_handler)
        router.register("daily_reminder", reminder_handler)
        router.register("translation_batch", translation_handler)
        router.register("triage.proxy_interest_score", ProxyInterestScoreJobHandler(pool_provider))
        router.register("personalization_model_training", PersonalizationTrainingJobHandler(pool_provider))
        router.register("arxiv_daily_count", ArxivDailyCountJobHandler(pool_provider))
        v2_handler = V2ReportJobHandler(
            pool_provider,
            worker_id=(worker_id or os.getenv("WORKER_ID", "").strip() or "worker-runtime"),
        )
        router.register("report_generation_v2", v2_handler)
        router.report_notifier = V2ReportFailureNotifier(v2_handler)
        return router

    from compute_worker.domain.llm_lineage import FilesystemLlmCallLogRepository
    from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore

    lineage_repository = FilesystemLlmCallLogRepository.from_environment()
    lineage_logger = LlmCallLogger(lineage_repository)
    provider = LoggedReportGenerationPort(
        GeminiAdapter(),
        lineage_logger,
        provider_name="gemini",
    )
    graph = ReportStateGraph(
        provider,
        validation_recorder=lineage_logger.record_validation,
        reconciliation_recorder=lineage_logger.reconcile_if_unknown,
    )
    resolver = PrivateReportSourceResolver(FilesystemPrivateArtifactStore.from_environment())
    router.register("report_generation", RealReportJobHandler(graph, resolver))
    if pool_provider is None:
        async def pool_provider():
            return await get_db_pool()

    from compute_worker.service.translation_handler import TranslationJobHandler
    router.register("translation_batch", TranslationJobHandler(pool_provider))
    v2_handler = V2ReportJobHandler(
        pool_provider,
        worker_id=(worker_id or os.getenv("WORKER_ID", "").strip() or "worker-runtime"),
    )
    router.register("report_generation_v2", v2_handler)
    router.register("arxiv_daily_count", ArxivDailyCountJobHandler(pool_provider))
    router.report_notifier = V2ReportFailureNotifier(v2_handler)

    from compute_worker.service.inactivity_generation_handler import InactivityGenerationJobHandler
    from compute_worker.service.daily_discovery_handler import DailyDiscoveryJobHandler
    from compute_worker.service.daily_reminder_handler import DailyReminderJobHandler
    from compute_worker.service.personalization_scoring_service import (
        ProxyInterestScoreJobHandler,
    )
    from compute_worker.service.personalization_training_handler import (
        PersonalizationTrainingJobHandler,
    )

    inactivity_handler = InactivityGenerationJobHandler(pool_provider)
    daily_handler = DailyDiscoveryJobHandler(pool_provider)
    reminder_handler = DailyReminderJobHandler(pool_provider)

    router.register("inactivity_autonomous_generation", inactivity_handler)
    router.register("inactivity_summary", inactivity_handler)
    router.register("daily_fetch", daily_handler)
    router.register("rank_candidates", daily_handler)
    router.register("daily_reminder", reminder_handler)
    router.register("triage.proxy_interest_score", ProxyInterestScoreJobHandler(pool_provider))
    router.register("personalization_model_training", PersonalizationTrainingJobHandler(pool_provider))
    return router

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


