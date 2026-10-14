"""real ONNX/PostgreSQL evidence for the two personalization consumers."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import onnx
from onnx import TensorProto, helper
import pytest

from compute_worker.app import get_job_router
from compute_worker.domain.daily_discovery import DiscoveryCandidate
from compute_worker.domain.inactivity_generation import InactivitySelectionDecision, InactivitySelectionOutput
from compute_worker.domain.job import Job, JobStatus
from compute_worker.job_runner import validate_worker_runtime_configuration
from compute_worker.service.daily_discovery import AsyncpgDailyDiscoveryRepository, DailyDiscoveryService
from compute_worker.service.inactivity_generation import AsyncpgInactivityRepository, InactivityGenerationService
from compute_worker.service.personalization_reranking import (
    PersonalizedDailyRanker,
    PersonalizedInactivitySelector,
)
from compute_worker.service.personalization_scoring import (
    AsyncpgEnglishEmbeddingCache,
    AsyncpgPersonalizationRepository,
    BoundedOnnxModelLoader,
    PersonalizationCandidate,
    PersonalizationScoringService,
    SELF_HOSTED_EMBEDDING_DIMENSION,
    SELF_HOSTED_EMBEDDING_MODEL_VERSION,
    SelfHostedEnglishAbstractEmbedding,
)
from support_database import create_test_pool


FIXED_NOW = datetime(2026, 9, 1, 1, tzinfo=timezone.utc)


class _TestArtifactStorage:
    """Isolated storage port double; all model inference below uses real ONNX Runtime."""

    def __init__(self) -> None:
        self.payloads: dict[str, bytes] = {}
        self.reads = 0

    async def get(self, object_key: str) -> bytes:
        self.reads += 1
        return self.payloads[object_key]


class _DailyFallback:
    def __init__(self) -> None:
        self.calls = 0

    async def rank(self, *, candidates, **_kwargs) -> tuple[str, ...]:
        self.calls += 1
        return tuple(candidate.canonical_id for candidate in reversed(candidates))


class _FinalSelector:
    def __init__(self) -> None:
        self.calls = 0
        self.received_ids: tuple[UUID, ...] = ()

    async def select(self, *, candidates, **_kwargs) -> InactivitySelectionOutput:
        self.calls += 1
        self.received_ids = tuple(candidate.paper_id for candidate in candidates)
        return InactivitySelectionOutput(
            decisions=tuple(
                InactivitySelectionDecision(
                    paper_id=candidate.paper_id,
                    selected=index == 0,
                    rationale="Gemini final selection",
                )
                for index, candidate in enumerate(candidates)
            )
        )


def _job(*, tenant_id: UUID | None = None, user_id: UUID | None = None, job_type: str = "rank_candidates") -> Job:
    return Job(
        job_id=uuid4(),
        tenant_id=tenant_id or uuid4(),
        user_id=user_id or uuid4(),
        job_type=job_type,
        status=JobStatus.RUNNING,
        correlation_id=uuid4(),
        created_at=FIXED_NOW,
        updated_at=FIXED_NOW,
    )


async def _clean(pool: asyncpg.Pool) -> None:
    await pool.execute(
        """DO $$ DECLARE item record; BEGIN
             FOR item IN (SELECT tablename FROM pg_tables WHERE schemaname='cortex' AND tablename <> 'alembic_version') LOOP
               EXECUTE 'TRUNCATE TABLE cortex.' || quote_ident(item.tablename) || ' CASCADE';
             END LOOP;
           END $$;"""
    )


def _onnx_payload(*, bias: float = 6.0) -> bytes:
    input_info = helper.make_tensor_value_info(
        "features", TensorProto.FLOAT, [None, SELF_HOSTED_EMBEDDING_DIMENSION]
    )
    output_info = helper.make_tensor_value_info("score", TensorProto.FLOAT, [None, 1])
    weights = helper.make_tensor(
        "weights",
        TensorProto.FLOAT,
        [SELF_HOSTED_EMBEDDING_DIMENSION, 1],
        [0.0] * SELF_HOSTED_EMBEDDING_DIMENSION,
    )
    bias_tensor = helper.make_tensor("bias", TensorProto.FLOAT, [1], [bias])
    model = helper.make_model(
        helper.make_graph(
            [helper.make_node("Gemm", ["features", "weights", "bias"], ["score"])],
            "f134_t15",
            [input_info],
            [output_info],
            [weights, bias_tensor],
        ),
        opset_imports=[helper.make_operatorsetid("", 17)],
    )
    model.ir_version = 9
    return model.SerializeToString()


async def _activate_model(
    pool: asyncpg.Pool,
    *,
    job: Job,
    storage: _TestArtifactStorage,
    payload: bytes,
    accuracy: float = 0.70,
    expected_calibration_error: float = 0.05,
) -> tuple[UUID, str]:
    registry_id = uuid4()
    artifact_hash = "sha256:" + sha256(payload).hexdigest()
    object_key = f"tenants/{job.tenant_id}/users/{job.user_id}/models/{artifact_hash.removeprefix('sha256:')}.onnx"
    manifest = {
        "format": "onnx",
        "sha256": artifact_hash,
        "input_schema_version": "paper-interest-features.v1",
        "output_schema_version": "personalization-output.v1",
        "embedding_model_version": SELF_HOSTED_EMBEDDING_MODEL_VERSION,
        "input_dimension": SELF_HOSTED_EMBEDDING_DIMENSION,
        "output_dimension": 1,
    }
    await pool.execute(
        """
        INSERT INTO model_registry(
            id,tenant_id,user_id,artifact_id,artifact_version,format,artifact_hash,manifest_json,
            input_schema_version,output_schema_version,runtime_version,lifecycle_state,metrics_ref,
            object_key,manifest_hash,byte_size,validated_at
        ) VALUES($1,$2,$3,'reranker','1.0.0','onnx',$4,$5::jsonb,
                 'paper-interest-features.v1','personalization-output.v1','onnxruntime-1.20','active',
                 'private://evaluations/reranker.json',$6,$7,$8,now())
        """,
        registry_id,
        job.tenant_id,
        job.user_id,
        artifact_hash,
        json.dumps(manifest),
        object_key,
        "sha256:" + sha256(json.dumps(manifest, sort_keys=True).encode("utf-8")).hexdigest(),
        len(payload),
    )
    await pool.execute(
        """
        INSERT INTO model_assignments(id,tenant_id,user_id,model_registry_id,assigned_at,active,reason)
        VALUES($1,$2,$3,$4,now(),true,'test_activation')
        """,
        uuid4(),
        job.tenant_id,
        job.user_id,
        registry_id,
    )
    await pool.executemany(
        """
        INSERT INTO model_metrics(id,model_registry_id,metric_name,metric_value,cohort,sample_count,evaluation_ref)
        VALUES($1,$2,$3,$4,'validation',30,'private://evaluations/reranker.json')
        """,
        [
            (uuid4(), registry_id, "accuracy", accuracy),
            (uuid4(), registry_id, "expected_calibration_error", expected_calibration_error),
        ],
    )
    storage.payloads[object_key] = payload
    return registry_id, object_key


async def _seed_labeled_days(pool: asyncpg.Pool, job: Job, *, count: int) -> None:
    for offset in range(count):
        offered_at = FIXED_NOW - timedelta(days=offset + 1)
        await pool.execute(
            """
            INSERT INTO training_examples(
                id,tenant_id,user_id,paper_revision_id,offered_at,interest_score,label_source,
                label_definition_version,embedding_model_version,feature_schema_version,created_at,updated_at
            ) VALUES($1,$2,$3,$4,$5,8,'manual','interest-label.v1',$6,'paper-interest-features.v1',$5,$5)
            """,
            uuid4(),
            job.tenant_id,
            job.user_id,
            f"history-{offset}",
            offered_at,
            SELF_HOSTED_EMBEDDING_MODEL_VERSION,
        )
    if count:
        abstract = "Historical original English abstract"
        vector = SelfHostedEnglishAbstractEmbedding().embed(abstract)
        await pool.execute(
            """
            INSERT INTO embeddings(
                id,tenant_id,user_id,paper_revision_id,embedding_model_version,dimension,vector,source_hash
            ) VALUES($1,$2,$3,'history-0',$4,$5,$6::vector,$7)
            """,
            uuid4(),
            job.tenant_id,
            job.user_id,
            SELF_HOSTED_EMBEDDING_MODEL_VERSION,
            SELF_HOSTED_EMBEDDING_DIMENSION,
            "[" + ",".join(format(value, ".9g") for value in vector) + "]",
            "sha256:" + sha256(abstract.encode("utf-8")).hexdigest(),
        )


def _scorer(pool: asyncpg.Pool, storage: _TestArtifactStorage) -> PersonalizationScoringService:
    embedder = SelfHostedEnglishAbstractEmbedding()
    return PersonalizationScoringService(
        repository=AsyncpgPersonalizationRepository(pool),
        embedding_cache=AsyncpgEnglishEmbeddingCache(pool, embedder),
        model_loader=BoundedOnnxModelLoader(storage),
    )


async def _seed_daily_candidates(pool: asyncpg.Pool, job: Job) -> None:
    category_id, slot_id, run_id = uuid4(), uuid4(), uuid4()
    local_date = FIXED_NOW.date()
    await pool.execute(
        "INSERT INTO categories(id,tenant_id,user_id,name) VALUES($1,$2,$3,'Machine Learning')",
        category_id,
        job.tenant_id,
        job.user_id,
    )
    await pool.execute(
        "INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank,is_active) VALUES($1,$2,$3,$4,1,true)",
        slot_id,
        job.tenant_id,
        job.user_id,
        category_id,
    )
    await pool.execute(
        "INSERT INTO research_goals(id,tenant_id,user_id,goal_text,effective_from) VALUES($1,$2,$3,'goal',now())",
        uuid4(),
        job.tenant_id,
        job.user_id,
    )
    await pool.execute(
        "INSERT INTO daily_discovery_runs(id,tenant_id,user_id,local_date,status,correlation_id) VALUES($1,$2,$3,$4,'fetched',$5)",
        run_id,
        job.tenant_id,
        job.user_id,
        local_date,
        job.correlation_id,
    )
    for rank in range(1, 3):
        await pool.execute(
            """
            INSERT INTO daily_discovery_candidates(
                id,run_id,tenant_id,user_id,topic_slot_id,search_mode,window_start,window_end,
                arxiv_id,source_revision,title,authors,abstract_en,source_url,published_at,search_rank
            ) VALUES($1,$2,$3,$4,$5,'current_day',$6,$7,$8,'v1',$9,'[]'::jsonb,$10,$11,$12,$13)
            """,
            uuid4(),
            run_id,
            job.tenant_id,
            job.user_id,
            slot_id,
            FIXED_NOW - timedelta(hours=2),
            FIXED_NOW,
            f"2609.0000{rank}",
            f"Candidate {rank}",
            f"Original English abstract candidate {rank}",
            f"https://arxiv.org/abs/2609.0000{rank}v1",
            FIXED_NOW - timedelta(minutes=rank),
            rank,
        )


def _daily_candidate() -> DiscoveryCandidate:
    return DiscoveryCandidate(
        id=uuid4(),
        topic_slot_id=uuid4(),
        topic_rank=1,
        search_mode="current_day",
        window_start=FIXED_NOW - timedelta(hours=1),
        window_end=FIXED_NOW,
        arxiv_id="2609.99999",
        source_revision="v1",
        title="Original candidate",
        authors=("Author",),
        abstract_en="Original English abstract for fallback testing",
        source_url="https://arxiv.org/abs/2609.99999v1",
        published_at=FIXED_NOW,
        search_rank=1,
    )


@pytest.mark.asyncio
async def test_daily_uses_real_gated_onnx_without_gemini_ranking() -> None:
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job()
        storage = _TestArtifactStorage()
        registry_id, _ = await _activate_model(pool, job=job, storage=storage, payload=_onnx_payload())
        await _seed_labeled_days(pool, job, count=30)
        await _seed_daily_candidates(pool, job)
        fallback = _DailyFallback()
        service = DailyDiscoveryService(
            repository=AsyncpgDailyDiscoveryRepository(pool),
            arxiv=object(),
            ranker=PersonalizedDailyRanker(scorer=_scorer(pool, storage), fallback=fallback),
        )

        result = await service.rank(job, now=FIXED_NOW)

        assert result.selected_count == 2
        assert fallback.calls == 0
        assert storage.reads == 1
        assert await pool.fetchval("SELECT count(*) FROM audit_log WHERE event_type='personalization_model_scored'") == 2
        assert await pool.fetchval("SELECT count(*) FROM score_explanations WHERE model_registry_id=$1", registry_id) == 2
        assert await pool.fetchval("SELECT count(*) FROM embeddings WHERE tenant_id=$1 AND user_id=$2", job.tenant_id, job.user_id) == 3
        explanation = _metadata(
            await pool.fetchval(
                "SELECT explanation_json FROM score_explanations WHERE model_registry_id=$1 ORDER BY id LIMIT 1",
                registry_id,
            )
        )
        assert explanation["references"][0]["paper_revision_id"] == "history-0"
        assert len(explanation["references"]) <= 5
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_tenant_cold_start_gate_and_tampered_artifact_fall_back_without_assignment_mutation() -> None:
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        storage = _TestArtifactStorage()
        job = _job()
        other_job = _job()
        await _activate_model(pool, job=other_job, storage=storage, payload=_onnx_payload(bias=5.5))
        fallback = _DailyFallback()
        ranker = PersonalizedDailyRanker(scorer=_scorer(pool, storage), fallback=fallback)
        candidate = _daily_candidate()

        await ranker.rank(job=job, research_goal="goal", candidates=(candidate,))
        assert fallback.calls == 1
        assert storage.reads == 0  # the other tenant/user assignment is never read

        registry_id, object_key = await _activate_model(pool, job=job, storage=storage, payload=_onnx_payload())
        await ranker.rank(job=job, research_goal="goal", candidates=(candidate,))
        assert fallback.calls == 2  # active artifact remains gated before 30 persisted labeled days

        await _seed_labeled_days(pool, job, count=30)
        storage.payloads[object_key] = b"tampered-onnx"
        await ranker.rank(job=job, research_goal="goal", candidates=(candidate,))
        assert fallback.calls == 3
        assert await pool.fetchval(
            "SELECT model_registry_id FROM model_assignments WHERE tenant_id=$1 AND user_id=$2 AND active=true",
            job.tenant_id,
            job.user_id,
        ) == registry_id
        reasons = await pool.fetch(
            "SELECT reason FROM audit_log WHERE tenant_id=$1 AND user_id=$2 AND event_type='personalization_model_abstained'",
            job.tenant_id,
            job.user_id,
        )
        assert {str(row["reason"]) for row in reasons} >= {
            "no_active_model",
            "insufficient_labeled_days",
            "runtime_abstained",
        }
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_inactivity_model_preranks_bounded_subset_and_retains_gemini_final_selection() -> None:
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job = _job(job_type="inactivity_autonomous_generation")
        storage = _TestArtifactStorage()
        await _activate_model(pool, job=job, storage=storage, payload=_onnx_payload())
        previous_day = (FIXED_NOW + timedelta(hours=7)).date() - timedelta(days=1)
        await pool.execute(
            "INSERT INTO research_goals(id,tenant_id,user_id,goal_text,effective_from) VALUES($1,$2,$3,'goal',now())",
            uuid4(),
            job.tenant_id,
            job.user_id,
        )
        await pool.execute(
            """INSERT INTO user_settings(id,tenant_id,user_id,timezone,fetch_time,notification_time,generation_config)
               VALUES($1,$2,$3,'Asia/Jakarta','08:00','09:00','{\"min_reports\":1,\"max_reports\":2}'::jsonb)""",
            uuid4(),
            job.tenant_id,
            job.user_id,
        )
        daily_list_id = uuid4()
        await pool.execute(
            "INSERT INTO daily_lists(id,tenant_id,user_id,local_date,status) VALUES($1,$2,$3,$4,'active')",
            daily_list_id,
            job.tenant_id,
            job.user_id,
            previous_day,
        )
        for rank in range(1, 6):
            paper_id = uuid4()
            await pool.execute(
                """
                INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,published_at,status)
                VALUES($1,$2,$3,$4,'v1',$5,'[]'::jsonb,$6,$7,'offered')
                """,
                paper_id,
                job.tenant_id,
                job.user_id,
                f"2608.1000{rank}",
                f"Untouched candidate {rank}",
                f"Original English abstract untouched {rank}",
                FIXED_NOW - timedelta(days=1),
            )
            await pool.execute(
                """
                INSERT INTO daily_list_items(id,tenant_id,user_id,daily_list_id,paper_id,rank,offered_at,triage_state)
                VALUES($1,$2,$3,$4,$5,$6,$7,'offered')
                """,
                uuid4(),
                job.tenant_id,
                job.user_id,
                daily_list_id,
                paper_id,
                rank,
                FIXED_NOW - timedelta(days=1),
            )
        final_selector = _FinalSelector()
        service = InactivityGenerationService(
            repository=AsyncpgInactivityRepository(pool),
            selector=PersonalizedInactivitySelector(
                scorer=_scorer(pool, storage),
                final_selector=final_selector,
            ),
        )

        result = await service.generate(job, now=FIXED_NOW)

        assert result.selected_count == 1
        assert final_selector.calls == 1
        assert len(final_selector.received_ids) == 4  # two times configured daily maximum
        route_rows = await pool.fetch(
            """
            SELECT metadata FROM audit_log
            WHERE tenant_id=$1 AND user_id=$2
              AND event_type IN ('inactivity_selected','inactivity_returned')
            ORDER BY id
            """,
            job.tenant_id,
            job.user_id,
        )
        routes = [(_metadata(row["metadata"]))["route"] for row in route_rows]
        assert routes.count("inactivity.final_selection") == 4
        assert routes.count("personalization_model") == 1
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'") == 1
    finally:
        await pool.close()


def test_production_composition_uses_private_durable_personalization_adapters(monkeypatch) -> None:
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
    validate_worker_runtime_configuration()

    async def pool_provider():
        raise AssertionError("production composition must remain lazy")

    router = get_job_router(pool_provider=pool_provider)
    assert {"daily_fetch", "rank_candidates", "inactivity_autonomous_generation"}.issubset(router._handlers)
    service_root = Path(__file__).parents[1] / "src" / "compute_worker" / "service"
    sources = "\n".join(
        (service_root / name).read_text(encoding="utf-8")
        for name in ("daily_discovery_handler.py", "inactivity_generation_handler.py", "personalization_scoring.py")
    )
    assert sources.count("PersonalizationScoringService.production") == 2
    assert "SupabasePrivateModelArtifactStorage" in sources
    assert not any(marker in sources for marker in ("Fake", "Mock", "InMemory", "Filesystem"))


def _metadata(value: object) -> dict[str, object]:
    return json.loads(value) if isinstance(value, str) else dict(value)
