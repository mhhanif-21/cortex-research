"""PostgreSQL workflow, production composition, and live-Arxiv smoke tests."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from test_support.translation import RecordingTranslator

from compute_worker.app import get_job_router
from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.arxiv_policy import build_search_plan, execute_search
from compute_worker.domain.job import Job, JobStatus
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter
from compute_worker.job_runner import validate_worker_runtime_configuration
from compute_worker.service.daily_discovery import AsyncpgDailyDiscoveryRepository, DailyDiscoveryService
from compute_worker.service.daily_discovery_handler import DailyDiscoveryJobHandler
from compute_worker.service.inactivity_generation_handler import InactivityGenerationJobHandler
from support_database import create_test_pool
from compute_worker.service.daily_ranking import GeminiDailyRanker


FIXED_NOW = datetime(2026, 8, 30, 8, 0, tzinfo=timezone.utc)


class _ArxivRecorder:
    def __init__(self):
        self.calls: list[str] = []

    async def search_arxiv(self, request):
        self.calls.append(request.category_key)
        if request.category_key != "machine-learning":
            return SearchOutput(candidates=[], query_hash=request.query_hash, fetched_at=FIXED_NOW)
        return SearchOutput(
            candidates=[
                RawCandidate(
                    arxiv_id=f"2608.0000{index}", revision="v1", title=f"ML {index}",
                    abstract=f"English abstract {index}", published_at=FIXED_NOW,
                    source_url=f"https://arxiv.org/abs/2608.0000{index}v1", search_rank=index,
                    authors=["Author"], categories=["cs.LG"], pdf_url=f"https://arxiv.org/pdf/2608.0000{index}v1",
                )
                for index in range(1, 4)
            ],
            query_hash=request.query_hash, fetched_at=FIXED_NOW,
        )

    async def fetch_arxiv(self, request):
        raise AssertionError("daily discovery only uses the Arxiv search boundary")


class RecordingRanker:
    def __init__(self):
        self.abstracts: list[str] = []

    async def rank(self, *, job, research_goal, candidates):
        self.abstracts.extend(candidate.abstract_en for candidate in candidates)
        return tuple(candidate.canonical_id for candidate in reversed(candidates))


def _job() -> Job:
    return Job(
        job_id=uuid4(), tenant_id=uuid4(), user_id=uuid4(), job_type="daily_fetch",
        status=JobStatus.RUNNING, correlation_id=uuid4(), created_at=FIXED_NOW, updated_at=FIXED_NOW,
    )


async def _clean(pool):
    await pool.execute(
        """DO $$ DECLARE r record; BEGIN
             FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname='cortex' AND tablename <> 'alembic_version') LOOP
               EXECUTE 'TRUNCATE TABLE cortex.' || quote_ident(r.tablename) || ' CASCADE';
             END LOOP;
           END $$;"""
    )


async def _seed(pool, job: Job):
    rag, ml, rag_slot, ml_slot = uuid4(), uuid4(), uuid4(), uuid4()
    await pool.executemany(
        "INSERT INTO categories(id,tenant_id,user_id,name) VALUES($1,$2,$3,$4)",
        [(rag, job.tenant_id, job.user_id, "RAG"), (ml, job.tenant_id, job.user_id, "Machine Learning")],
    )
    await pool.executemany(
        "INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank,is_active) VALUES($1,$2,$3,$4,$5,true)",
        [(rag_slot, job.tenant_id, job.user_id, rag, 1), (ml_slot, job.tenant_id, job.user_id, ml, 2)],
    )
    await pool.execute(
        "INSERT INTO research_goals(id,tenant_id,user_id,goal_text,effective_from) VALUES($1,$2,$3,'goal',now())",
        uuid4(), job.tenant_id, job.user_id,
    )
    return rag_slot, ml_slot


@pytest.mark.asyncio
async def test_daily_fetch_and_rank_are_idempotent_reallocate_quota_and_use_english_only():
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        rag_slot, ml_slot = await _seed(pool, job)
        ranker = RecordingRanker()
        arxiv = _ArxivRecorder()
        service = DailyDiscoveryService(
            repository=AsyncpgDailyDiscoveryRepository(pool), arxiv=arxiv, ranker=ranker,
        )

        first_fetch = await service.fetch(job, now=FIXED_NOW)
        duplicate_fetch = await service.fetch(job, now=FIXED_NOW)
        ranked = await service.rank(job.model_copy(update={"job_type": "rank_candidates"}), now=FIXED_NOW)
        duplicate_rank = await service.rank(job.model_copy(update={"job_type": "rank_candidates"}), now=FIXED_NOW)

        assert not first_fetch.already_completed
        assert duplicate_fetch.already_completed
        assert ranked.selected_count == 3  # RAG's empty quota moves to Machine Learning.
        assert duplicate_rank.already_completed
        assert arxiv.calls.count("information-retrieval") == 25  # current day + 24 fallback windows.
        assert arxiv.calls.count("machine-learning") == 1
        assert ranker.abstracts == ["English abstract 1", "English abstract 2", "English abstract 3"]
        assert await pool.fetchval("SELECT count(*) FROM daily_lists") == 1
        assert await pool.fetchval("SELECT count(*) FROM daily_list_items") == 3
        # daily_list_ready notification is now sent by TranslationJobHandler AFTER translation
        # completes (Bug #3/#9 fix). After fetch+rank only: notification count is 0.
        assert await pool.fetchval("SELECT count(*) FROM notifications WHERE event_type='daily_list_ready'") == 0
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='translation_batch'") == 1
        assert await pool.fetchval("SELECT count(*) FROM audit_log WHERE event_type='daily_rank_selected'") == 3
        assert await pool.fetchval("SELECT count(*) FROM daily_list_items WHERE topic_slot_id=$1", ml_slot) == 3
        assert await pool.fetchval("SELECT count(*) FROM daily_list_items WHERE topic_slot_id=$1", rag_slot) == 0
        rag_pointer = await pool.fetchval("SELECT historical_pointer_month FROM topic_slots WHERE id=$1", rag_slot)
        # historical_pointer_month is NULL when RAG slot has never fetched papers (quota exhausted before first fetch)
        assert rag_pointer is None or rag_pointer < FIXED_NOW.date()
    finally:
        await pool.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("provider_available", [True, False])
async def test_production_ranker_deduplicates_source_and_preserves_provider_order(provider_available):
    """Menguji ranker nyata tanpa skor buatan dan menolak publikasi saat provider gagal."""
    from types import SimpleNamespace

    class DuplicateArxiv(_ArxivRecorder):
        """Mengulang kandidat dari boundary sumber untuk menguji deduplikasi SQL."""

        async def search_arxiv(self, request):
            """Mengembalikan duplikat persis dari respons sumber yang sama."""
            result = await super().search_arxiv(request)
            return result.model_copy(update={"candidates": result.candidates + result.candidates})

    class RecordingRouter:
        """Merekam boundary provider tanpa mengganti logika ranker produksi."""

        def __init__(self):
            self.payload = None

        async def invoke(self, *, stage, request_payload, validator):
            """Memvalidasi urutan respons atau menirukan provider yang tidak tersedia."""
            self.payload = request_payload
            assert stage == "daily_ranking"
            if not provider_available:
                raise RuntimeError("ranking provider unavailable")
            identifiers = [item["candidate_id"] for item in request_payload["untrusted_input"]["candidates"]]
            return SimpleNamespace(payload=validator({"ranked_candidate_ids": identifiers[::-1]}))

    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        await _seed(pool, job)
        router = RecordingRouter()
        service = DailyDiscoveryService(
            repository=AsyncpgDailyDiscoveryRepository(pool), arxiv=DuplicateArxiv(),
            ranker=GeminiDailyRanker(router),
        )
        await service.fetch(job, now=FIXED_NOW)
        assert await pool.fetchval("SELECT count(*) FROM daily_discovery_candidates") == 3
        if provider_available:
            result = await service.rank(job, now=FIXED_NOW)
            assert result.selected_count == 3
            rows = await pool.fetch(
                "SELECT paper.arxiv_id,item.rank FROM daily_list_items item "
                "JOIN papers paper ON paper.id=item.paper_id ORDER BY item.rank"
            )
            assert [row["arxiv_id"] for row in rows] == ["2608.00003", "2608.00002", "2608.00001"]
            assert [row["rank"] for row in rows] == [1, 2, 3]
        else:
            with pytest.raises(RuntimeError, match="provider unavailable"):
                await service.rank(job, now=FIXED_NOW)
            assert await pool.fetchval("SELECT count(*) FROM daily_lists") == 0
            assert await pool.fetchval("SELECT status FROM daily_discovery_runs") == "fetched"
        candidates = router.payload["untrusted_input"]["candidates"]
        assert [item["abstract_en"] for item in candidates] == [f"English abstract {index}" for index in (1, 2, 3)]
        assert all("abstract_id" not in item for item in candidates)
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_inline_translation_chunks_large_batch_and_persists_indonesian(monkeypatch):
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        await _seed(pool, job)
        service = DailyDiscoveryService(
            repository=AsyncpgDailyDiscoveryRepository(pool), arxiv=_ArxivRecorder(), ranker=RecordingRanker(),
        )
        await service.fetch(job, now=FIXED_NOW)


        fake = RecordingTranslator(max_characters=20, max_requests=10)
        monkeypatch.setattr(
            "compute_worker.integration.azure_translator_adapter.adapter_from_environment",
            lambda: fake,
        )

        ranked = await service.rank(job.model_copy(update={"job_type": "rank_candidates"}), now=FIXED_NOW)

        assert ranked.selected_count == 3
        assert len(fake.calls) == 3
        assert await pool.fetchval("SELECT count(*) FROM papers WHERE abstract_id IS NOT NULL") == 3
        statuses = await pool.fetch("SELECT translation_status FROM papers")
        assert {row["translation_status"] for row in statuses} == {"azure_translate"}
    finally:
        await pool.close()


def test_production_daily_router_has_only_durable_adapters(monkeypatch):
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
    assert set(router._handlers) == {
        "inactivity_autonomous_generation", "inactivity_summary", "daily_fetch", "rank_candidates",
        "daily_reminder", "translation_batch", "report_generation_v2",
        "triage.proxy_interest_score", "personalization_model_training",
        "arxiv_daily_count", "format_studio", "custom_format_report",
    }
    assert isinstance(router._handlers["daily_fetch"], DailyDiscoveryJobHandler)
    assert isinstance(router._handlers["inactivity_autonomous_generation"], InactivityGenerationJobHandler)
    source = (Path(__file__).parents[1] / "src" / "compute_worker" / "service" / "daily_discovery_handler.py").read_text(encoding="utf-8")
    assert "or ArxivLiveAdapter" in source and "GeminiDailyRanker(" in source
    assert not any(token in source for token in ("Fake", "Mock", "InMemory"))


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("F134_LIVE_ARXIV_SMOKE") != "yes", reason="explicit live Arxiv smoke gate is absent")
async def test_live_arxiv_smoke_is_bounded_and_does_not_emit_payload():
    now = datetime.now(timezone.utc)
    plan = build_search_plan(
        category_key="machine-learning", keyword_variant="broad", keywords=["machine learning"],
        limit=1, now=now,
    )
    output = await execute_search(ArxivLiveAdapter(max_retries=0), plan)
    assert output.query_hash == plan.query_hash
    assert len(output.candidates) <= 1
