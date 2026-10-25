"""Layanan scoring personalization dan skor proxy triase untuk worker."""

from __future__ import annotations

from compute_worker.service.bounded_execution import run_blocking

import json
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any, Awaitable, Callable, Sequence
from uuid import UUID, uuid4

from compute_worker.domain.job import Job, JobExecutionResult
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.service.personalization_scoring_embedding import (
    AsyncpgEnglishEmbeddingCache,
    SelfHostedEnglishAbstractEmbedding,
)
from compute_worker.service.personalization_scoring_onnx import BoundedOnnxModelLoader
from compute_worker.service.personalization_scoring_storage import (
    AsyncpgPersonalizationRepository,
    SupabasePrivateModelArtifactStorage,
)
from compute_worker.service.personalization_scoring_types import (
    MAX_EXPECTED_CALIBRATION_ERROR,
    MIN_DAILY_ACCURACY,
    MIN_DAILY_LABELED_DAYS,
    ActivePersonalizationModel,
    PersonalizationCandidate,
    PersonalizationScoringOutcome,
)
from compute_worker.service.personalization_scoring_utils import (
    _bounded_scores,
    _feature_contract,
)


PROXY_SCORE_JOB_TYPE = "triage.proxy_interest_score"
PROXY_ACCEPT_DEFER_RANGE = (7, 10)
PROXY_REJECT_RANGE = (1, 6)


class ProxyScoreError(ValueError):
    """Dibangkitkan saat payload skor proxy tidak valid atau tidak konsisten."""


def proxy_interest_score(*, decision_id: str, score_range: Sequence[Any]) -> int:
    """Menghasilkan skor proxy deterministik di dalam rentang BIZ-013."""

    if len(score_range) != 2:
        raise ProxyScoreError("score_range must contain exactly two bounds")
    try:
        low, high = int(score_range[0]), int(score_range[1])
    except (TypeError, ValueError) as exc:
        raise ProxyScoreError("score_range bounds must be integers") from exc
    if not 1 <= low <= high <= 10:
        raise ProxyScoreError("score_range must stay within 1-10")
    digest = sha256(f"{decision_id}:{low}:{high}".encode("utf-8")).digest()
    span = high - low + 1
    return low + int.from_bytes(digest[:8], "big") % span


def _range_for_action(action: str) -> tuple[int, int]:
    """Memilih rentang skor proxy sesuai keputusan accept atau reject pengguna."""
    if action == "reject":
        return PROXY_REJECT_RANGE
    if action in {"accept", "defer"}:
        return PROXY_ACCEPT_DEFER_RANGE
    raise ProxyScoreError("triage decision action is not supported")


class ProxyInterestScoreJobHandler(JobHandler):
    """Handler job triage.proxy_interest_score yang menulis balik skor proxy."""

    def __init__(self, pool_provider: Callable[[], Awaitable[Any]]) -> None:
        """Mengikat pool_provider untuk operasi ProxyInterestScoreJobHandler."""
        self._pool_provider = pool_provider

    async def handle(self, job: Job, context: JobContext) -> JobExecutionResult:
        """Menangani job perhitungan skor minat melalui layanan personalisasi."""
        del context
        try:
            payload = self._payload(job)
        except ProxyScoreError as exc:
            return JobExecutionResult.terminal_failure("proxy_score_payload_invalid", str(exc))
        pool = await self._pool_provider()
        try:
            async with pool.acquire() as connection:
                async with connection.transaction():
                    return await self._apply(connection, job=job, payload=payload)
        except ProxyScoreError as exc:
            return JobExecutionResult.terminal_failure("proxy_score_payload_invalid", str(exc))

    @staticmethod
    def _payload(job: Job) -> dict[str, Any]:
        """Mengurai payload job skor proxy dan memvalidasi struktur data yang diperlukan."""
        if not job.payload_ref:
            raise ProxyScoreError("proxy score job payload is missing")
        try:
            payload = json.loads(job.payload_ref)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ProxyScoreError("proxy score job payload is not valid JSON") from exc
        if not isinstance(payload, dict) or not str(payload.get("decision_id", "")).strip():
            raise ProxyScoreError("proxy score job payload lacks decision_id")
        return payload

    async def _apply(self, connection: Any, *, job: Job, payload: dict[str, Any]) -> JobExecutionResult:
        """Menerapkan hasil skor proxy pada label keputusan triase secara persisten."""
        decision_id = self._decision_id(payload["decision_id"])
        decision = await connection.fetchrow(
            """
            SELECT id, paper_id, action, interest_score, score_source
            FROM triage_decisions
            WHERE id=$1 AND tenant_id=$2 AND user_id=$3
            FOR UPDATE
            """,
            decision_id,
            job.tenant_id,
            job.user_id,
        )
        if decision is None:
            return JobExecutionResult.terminal_failure(
                "proxy_score_decision_missing", "triage decision is not available"
            )
        if decision["interest_score"] is not None:
            return JobExecutionResult.success(metrics=self._metrics(decision_id, decision["interest_score"]))
        action = str(decision["action"])
        try:
            expected_range = _range_for_action(action)
            score = proxy_interest_score(decision_id=str(decision_id), score_range=payload.get("score_range", ()))
        except ProxyScoreError as exc:
            return JobExecutionResult.terminal_failure("proxy_score_range_invalid", str(exc))
        if int(payload["score_range"][0]) < expected_range[0] or int(payload["score_range"][1]) > expected_range[1]:
            return JobExecutionResult.terminal_failure(
                "proxy_score_range_invalid", "score_range does not match the triage action"
            )
        paper_id = str(decision["paper_id"])
        updates = await connection.execute(
            """
            UPDATE training_examples
            SET interest_score=$1, label_source='llm_proxy', updated_at=now(), version=version+1
            WHERE tenant_id=$2 AND user_id=$3 AND paper_revision_id=$4 AND interest_score IS NULL
            """,
            score,
            job.tenant_id,
            job.user_id,
            paper_id,
        )
        if updates.endswith("0"):
            existing = await connection.fetchval(
                """
                SELECT interest_score FROM training_examples
                WHERE tenant_id=$1 AND user_id=$2 AND paper_revision_id=$3 AND interest_score IS NOT NULL
                ORDER BY created_at DESC, id DESC LIMIT 1
                """,
                job.tenant_id,
                job.user_id,
                paper_id,
            )
            if existing is None:
                return JobExecutionResult.terminal_failure(
                    "proxy_score_example_missing", "training example row is not available"
                )
            score = int(existing)
        await connection.execute(
            """
            UPDATE triage_decisions
            SET interest_score=$1, score_source='llm_proxy', updated_at=now(), version=version+1
            WHERE id=$2 AND tenant_id=$3 AND user_id=$4 AND score_source IS DISTINCT FROM 'manual'
            """,
            score,
            decision_id,
            job.tenant_id,
            job.user_id,
        )
        await connection.execute(
            """
            INSERT INTO audit_log(
                id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id,
                created_at,updated_at
            ) VALUES($1,$2,$3,'triage_proxy_score_assigned','triage_decision',$4,
                     'BIZ-013 deterministic proxy score',$5::jsonb,$6,now(),now())
            """,
            uuid4(),
            job.tenant_id,
            job.user_id,
            str(decision_id),
            json.dumps({"interest_score": score, "score_range": list(payload["score_range"]), "action": action}),
            job.correlation_id,
        )
        return JobExecutionResult.success(metrics=self._metrics(decision_id, score))

    @staticmethod
    def _decision_id(value: Any) -> UUID:
        """Mengambil UUID keputusan triase yang menjadi target job skor proxy."""
        try:
            return UUID(str(value))
        except (TypeError, ValueError) as exc:
            raise ProxyScoreError("decision_id must be a UUID") from exc

    @staticmethod
    def _metrics(decision_id: UUID, score: Any) -> dict[str, object]:
        """Membangun metadata metrik skor proxy tanpa menyimpan konten prompt."""
        return {"decision_id": str(decision_id), "interest_score": int(score)}


class PersonalizationScoringService:
    """One bounded scorer shared by daily model-only and inactivity pre-ranking."""

    def __init__(
        self,
        *,
        repository: AsyncpgPersonalizationRepository,
        embedding_cache: AsyncpgEnglishEmbeddingCache,
        model_loader: BoundedOnnxModelLoader,
    ) -> None:
        """Mengikat repository, embedding_cache, model_loader untuk operasi PersonalizationScoringService."""
        self._repository = repository
        self._embedding_cache = embedding_cache
        self._model_loader = model_loader

    @classmethod
    def production(cls, pool: Any) -> "PersonalizationScoringService":
        """Membangun layanan skoring personalisasi dalam konfigurasi produksi."""
        embedder = SelfHostedEnglishAbstractEmbedding()
        return cls(
            repository=AsyncpgPersonalizationRepository(pool),
            embedding_cache=AsyncpgEnglishEmbeddingCache(pool, embedder),
            model_loader=BoundedOnnxModelLoader(SupabasePrivateModelArtifactStorage.from_environment()),
        )

    async def score(
        self,
        *,
        job: Job,
        candidates: Sequence[PersonalizationCandidate],
        consumer: str,
    ) -> PersonalizationScoringOutcome:
        """Menghitung skor personalisasi untuk sekumpulan kandidat tertentu."""
        if not candidates:
            return PersonalizationScoringOutcome()
        if consumer not in {"daily_ranking", "inactivity_pre_ranking"}:
            raise ValueError("personalization consumer is not supported")
        model: ActivePersonalizationModel | None = None
        try:
            model = await self._repository.active_model(job)
            if model is None:
                return await self._abstain(job, candidates, consumer, "no_active_model")
            contract, reason = _feature_contract(model)
            if contract is None:
                return await self._abstain(job, candidates, consumer, reason or "model_contract_invalid")
            if consumer == "daily_ranking":
                gate_reason = await self._daily_gate(job, model)
                if gate_reason is not None:
                    return await self._abstain(job, candidates, consumer, gate_reason)
            feature_vectors: dict[str, tuple[float, ...]] = {}
            for candidate in candidates:
                vector = await self._embedding_cache.vector_for(
                    job=job,
                    candidate=candidate,
                    embedding_model_version=contract.embedding_model_version,
                    expected_dimension=contract.input_dimension,
                )
                if vector is None:
                    return await self._abstain(job, candidates, consumer, "embedding_unavailable")
                feature_vectors[candidate.candidate_id] = vector
            loaded = await self._model_loader.load(model=model, contract=contract)
            raw_scores = await run_blocking(loaded.infer, tuple(feature_vectors[candidate.candidate_id] for candidate in candidates))
            scores = _bounded_scores(candidates, raw_scores, model.accuracy)
            scored_at = datetime.now(timezone.utc)
            await self._repository.record_scores(
                job=job,
                consumer=consumer,
                model=model,
                contract=contract,
                candidates=candidates,
                scores=scores,
                feature_vectors=feature_vectors,
                scored_at=scored_at,
            )
            return PersonalizationScoringOutcome(scores=scores, model_version=model.version_label)
        except Exception:
            # A malformed private artifact, feature/cache failure, or incompatible
            # runtime must not mutate the active assignment or synthesize a score.
            return await self._abstain(job, candidates, consumer, "runtime_abstained")

    async def _daily_gate(self, job: Job, model: ActivePersonalizationModel) -> str | None:
        """Memeriksa kelayakan inferensi personalisasi terhadap gate harian pengguna."""
        if await self._repository.labeled_day_count(job) < MIN_DAILY_LABELED_DAYS:
            return "insufficient_labeled_days"
        if model.accuracy is None or model.accuracy < MIN_DAILY_ACCURACY:
            return "active_accuracy_below_threshold"
        if (
            model.expected_calibration_error is None
            or model.expected_calibration_error > MAX_EXPECTED_CALIBRATION_ERROR
        ):
            return "calibration_gate_unmet"
        return None

    async def _abstain(
        self,
        job: Job,
        candidates: Sequence[PersonalizationCandidate],
        consumer: str,
        reason: str,
    ) -> PersonalizationScoringOutcome:
        """Membangun hasil abstain saat skor personalisasi belum dapat dipercaya."""
        try:
            await self._repository.record_abstention(
                job=job, candidates=candidates, consumer=consumer, reason=reason,
            )
        except Exception:
            # An audit write outage cannot turn an abstention into an unsafe score.
            pass
        return PersonalizationScoringOutcome(abstained_reason=reason)
