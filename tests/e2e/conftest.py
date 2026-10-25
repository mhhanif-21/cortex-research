"""Harness E2E lintas-proses: HTTP Core, job_queue, worker asli, PostgreSQL nyata.

Alur diuji dari batas HTTP Core, melewati tabel ``job_queue``, dieksekusi oleh
handler worker asli, lalu diverifikasi pada tabel hasil. Hanya batas jaringan
eksternal (arXiv, Gemini, Azure Translator) yang digantikan objek deterministik.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import asyncpg
import jwt
import psycopg2
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

sys.path.insert(0, str(Path(__file__).parent))

import fakes  # noqa: E402

from compute_worker.app import app as worker_app  # noqa: E402
from compute_worker.app import get_db_pool as worker_get_db_pool  # noqa: E402
from compute_worker.app import get_job_router as worker_get_job_router  # noqa: E402
from compute_worker.repository.database_pool import create_worker_pool  # noqa: E402
from compute_worker.domain.router import JobRouter  # noqa: E402
from compute_worker.integration.v2_normalized_paper_loader import (  # noqa: E402
    AsyncpgV2NormalizedPaperLoader,
)
from compute_worker.service.daily_discovery_handler import (  # noqa: E402
    DailyDiscoveryJobHandler,
)
from compute_worker.service.daily_reminder_handler import (  # noqa: E402
    DailyReminderJobHandler,
)
from compute_worker.service.arxiv_daily_counter import ArxivDailyCountJobHandler  # noqa: E402
from tests.e2e.support_arxiv_count import count_adapter  # noqa: E402
from compute_worker.service.inactivity_generation_handler import (  # noqa: E402
    InactivityGenerationJobHandler,
)
from compute_worker.service.translation_handler import TranslationJobHandler  # noqa: E402
from compute_worker.service.v2_report_handler import (  # noqa: E402
    V2ReportFailureNotifier,
    V2ReportJobHandler,
)

from core_service.api.custom_search import set_custom_search_service  # noqa: E402
from core_service.api.manual_arxiv import set_manual_arxiv_service  # noqa: E402
from core_service.app import create_app  # noqa: E402
from core_service.infrastructure.custom_search_runtime import (  # noqa: E402
    AsyncpgCustomSearchRepository,
    CustomSearchService,
)
from core_service.infrastructure.manual_arxiv_runtime import (  # noqa: E402
    AsyncpgManualArxivRepository,
    ManualArxivService,
)
from core_service.infrastructure.supabase_runtime import (  # noqa: E402
    configure_core_runtime_from_environment,
    reset_core_runtime,
)

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex")
JWT_SECRET = "e2e-jwt-secret-value-0123456789abcdef"
UNDO_SECRET = "e2e-undo-secret-value-0123456789abcdef"
WORKER_INTERNAL_TOKEN = "e2e-worker-internal-token-0123456789abcdef"
MANUAL_QUOTA = "50"
_CORE_CAPABILITIES = (
    "papers,triage,settings,library,model-routes,manual-arxiv,custom-search"
)


def _truncate() -> None:
    conn = psycopg2.connect(
        DB_URL, options="-c search_path=cortex,pg_catalog,public"
    )
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(
        """
        DO $$ DECLARE
            r RECORD;
        BEGIN
            FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname = 'cortex' AND tablename != 'alembic_version') LOOP
                EXECUTE format('TRUNCATE TABLE cortex.%I CASCADE', r.tablename);
            END LOOP;
        END $$;
        """
    )
    cur.execute("TRUNCATE auth.users CASCADE;")
    conn.close()


@pytest.fixture(scope="session", autouse=True)
def run_migrations():
    """Menunggu PostgreSQL lalu menjalankan seluruh migrasi Alembic sekali per sesi."""

    for _ in range(30):
        try:
            psycopg2.connect(
                DB_URL, options="-c search_path=cortex,pg_catalog,public"
            ).close()
            break
        except Exception:
            time.sleep(1)
    else:
        pytest.fail("test database is not ready")

    core_service_dir = "/workspace/core-service"
    if not os.path.exists(core_service_dir):
        core_service_dir = str(Path(__file__).parents[2] / "core-service")
    result = subprocess.run(
        ["alembic", "upgrade", "head"], cwd=core_service_dir, capture_output=True, text=True
    )
    assert result.returncode == 0, f"alembic upgrade failed: {result.stderr}"


def mint_token(user_id: UUID, *, secret: str = JWT_SECRET) -> str:
    """Menerbitkan token HS256 non-production yang diterima runtime Core."""

    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "aud": "authenticated",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        secret,
        algorithm="HS256",
    )


def _set_core_env(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "test")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", _CORE_CAPABILITIES)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("SUPABASE_JWT_AUDIENCE", "authenticated")
    monkeypatch.setenv("UNDO_SECRET_KEY", UNDO_SECRET)
    monkeypatch.setenv("MANUAL_REPORT_DAILY_QUOTA", MANUAL_QUOTA)
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.delenv("SUPABASE_URL", raising=False)


def _set_worker_env(monkeypatch) -> None:
    monkeypatch.setenv("WORKER_RUNTIME_MODE", "local")
    monkeypatch.setenv("WORKER_ID", "e2e-worker")
    monkeypatch.setenv("PROVIDER_MODE", "gemini")
    monkeypatch.setenv("LIVE_PROVIDER_SMOKE_ENABLED", "true")
    monkeypatch.setenv("TERMINAL_LIVE_GEMINI_APPROVED", "yes")
    monkeypatch.setenv("GEMINI_API_KEY", "e2e-gemini-key")
    monkeypatch.setenv("GEMINI_DAILY_RANKING_ENABLED", "true")
    monkeypatch.setenv("GEMINI_INACTIVITY_SELECTION_ENABLED", "true")
    monkeypatch.setenv("LLM_MAX_CALLS_PER_RUN", "30")
    monkeypatch.setenv("MAX_WAKE_JOBS", "20")
    monkeypatch.setenv("WORKER_INTERNAL_TOKEN", WORKER_INTERNAL_TOKEN)


def _build_worker_router(
    pool,
    stage_transport: fakes.FakeStageTransport,
    discovery_adapter: fakes.FakeArxivDiscoveryAdapter,
    inactivity_selector: fakes.FakeInactivitySelector,
) -> JobRouter:
    async def pool_provider():
        return pool

    router = JobRouter()
    v2_handler = V2ReportJobHandler(
        pool_provider,
        worker_id="e2e-worker",
        transport_factory=lambda: stage_transport,
        source_loader_factory=lambda active_pool: AsyncpgV2NormalizedPaperLoader(
            active_pool,
            acquirer=fakes.FakeHtmlAcquirer(),
            normalizer=fakes.FakeNormalizer(),
            pdf_acquirer=fakes.FakePdfAcquirer(),
        ),
    )
    router.register("report_generation_v2", v2_handler)
    router.report_notifier = V2ReportFailureNotifier(v2_handler)
    router.register(
        "translation_batch",
        TranslationJobHandler(pool_provider, translator_factory=lambda: fakes.FakeTranslator()),
    )
    daily_handler = DailyDiscoveryJobHandler(
        pool_provider,
        arxiv_factory=lambda: discovery_adapter,
        ranker_factory=lambda *_: fakes.FakeDailyRanker(),
        scorer_factory=lambda _pool: fakes.FakeScorer(),
        transport_factory=lambda: stage_transport,
    )
    router.register("daily_fetch", daily_handler)
    router.register("rank_candidates", daily_handler)

    inactivity_handler = InactivityGenerationJobHandler(
        pool_provider,
        selector_factory=lambda *_: inactivity_selector,
        scorer_factory=lambda _pool: fakes.FakeScorer(),
        transport_factory=lambda: stage_transport,
    )
    router.register("inactivity_autonomous_generation", inactivity_handler)
    router.register("inactivity_summary", inactivity_handler)
    router.register("daily_reminder", DailyReminderJobHandler(pool_provider))
    router.register("arxiv_daily_count", ArxivDailyCountJobHandler(pool_provider, adapter=count_adapter()))
    return router


class Harness:
    """Objek uji yang menyatukan pool, klien Core, klien worker, dan fakes."""

    def __init__(
        self,
        pool,
        api_pool,
        worker_pool,
        core_client: AsyncClient,
        worker_client: AsyncClient,
        stage_transport: fakes.FakeStageTransport,
        discovery_adapter: fakes.FakeArxivDiscoveryAdapter,
        inactivity_selector: fakes.FakeInactivitySelector,
        router: JobRouter,
    ) -> None:
        self.pool = pool
        self.api_pool = api_pool
        self.worker_pool = worker_pool
        self.core = core_client
        self.worker = worker_client
        self.stage_transport = stage_transport
        self.discovery_adapter = discovery_adapter
        self.inactivity_selector = inactivity_selector
        self.router = router

    def auth_headers(
        self,
        user_id: UUID,
        *,
        idempotency_key: str | None = None,
        correlation_id: UUID | None = None,
    ) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {mint_token(user_id)}"}
        if idempotency_key is not None:
            headers["X-Idempotency-Key"] = idempotency_key
        if correlation_id is not None:
            headers["X-Correlation-ID"] = str(correlation_id)
        return headers

    async def wake(self) -> int:
        response = await self.worker.post(
            "/v1/internal/wake",
            headers={"Authorization": f"Bearer {WORKER_INTERNAL_TOKEN}"},
        )
        assert response.status_code == 202, response.text
        return int(response.json()["processed_count"])

    async def drain(self, *, max_rounds: int = 25) -> int:
        total = 0
        for _ in range(max_rounds):
            processed = await self.wake()
            total += processed
            if processed == 0:
                break
        return total

    def set_arxiv_adapter(self, adapter: fakes.FakeArxivMetadataAdapter) -> None:
        set_manual_arxiv_service(
            ManualArxivService(
                AsyncpgManualArxivRepository(self.api_pool, int(MANUAL_QUOTA)), adapter
            )
        )
        set_custom_search_service(
            CustomSearchService(AsyncpgCustomSearchRepository(self.api_pool), adapter)
        )


@pytest_asyncio.fixture
async def harness(run_migrations, monkeypatch):
    """Menyiapkan database bersih, runtime Core nyata, dan worker dengan fakes eksternal."""

    _truncate()
    _set_core_env(monkeypatch)
    _set_worker_env(monkeypatch)
    pool = await asyncpg.create_pool(
        DB_URL,
        server_settings={"search_path": "cortex,pg_catalog,public"},
    )
    api_pool = await configure_core_runtime_from_environment()
    assert api_pool is not None, "core runtime pool must be created in test mode"
    worker_pool = await create_worker_pool(DB_URL)

    adapter = fakes.FakeArxivMetadataAdapter()
    set_manual_arxiv_service(
        ManualArxivService(AsyncpgManualArxivRepository(api_pool, int(MANUAL_QUOTA)), adapter)
    )
    set_custom_search_service(
        CustomSearchService(AsyncpgCustomSearchRepository(api_pool), adapter)
    )

    stage_transport = fakes.FakeStageTransport()
    discovery_adapter = fakes.FakeArxivDiscoveryAdapter()
    inactivity_selector = fakes.FakeInactivitySelector()
    router = _build_worker_router(
        worker_pool, stage_transport, discovery_adapter, inactivity_selector
    )

    async def _pool_override():
        return worker_pool

    worker_app.dependency_overrides[worker_get_db_pool] = _pool_override
    worker_app.dependency_overrides[worker_get_job_router] = lambda: router

    core_client = AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://core.test"
    )
    worker_client = AsyncClient(
        transport=ASGITransport(app=worker_app), base_url="http://worker.test"
    )
    try:
        yield Harness(
            pool,
            api_pool,
            worker_pool,
            core_client,
            worker_client,
            stage_transport,
            discovery_adapter,
            inactivity_selector,
            router,
        )
    finally:
        await core_client.aclose()
        await worker_client.aclose()
        worker_app.dependency_overrides.clear()
        reset_core_runtime()
        await pool.close()
        await api_pool.close()
        await worker_pool.close()


@pytest.fixture(autouse=True)
def isolated_arxiv_catalog(monkeypatch):
    """Menyekat I/O taxonomy eksternal; parser dan resolver produksi tetap dijalankan."""
    from core_service.infrastructure import category_catalog_runtime as catalog

    catalog.reset_arxiv_catalog_cache()
    monkeypatch.setattr(catalog, "_fetch_taxonomy_html", lambda _url: "")
    yield
    catalog.reset_arxiv_catalog_cache()
