"""Durable, bounded ONNX personalization scoring for the two F134 consumers.

The Worker owns the self-hosted English-abstract feature cache and reads the
already activated owner-scoped ONNX artifact.  It never changes a model
assignment: every incompatibility produces a typed abstention so the caller
can use its approved Gemini path.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
import re
from typing import Any, Mapping, Protocol, Sequence
from uuid import UUID, uuid4

import httpx
import numpy as np
import onnxruntime as ort

from compute_worker.domain.job import Job


FEATURE_SCHEMA_VERSION = "paper-interest-features.v1"
OUTPUT_SCHEMA_VERSION = "personalization-output.v1"
SELF_HOSTED_EMBEDDING_MODEL_VERSION = "self-hosted-token-hash.v1"
SELF_HOSTED_EMBEDDING_DIMENSION = 128
MAX_LOADED_MODELS = 8
MAX_EXPLANATION_REFERENCES = 5
MIN_DAILY_LABELED_DAYS = 30
MIN_DAILY_ACCURACY = 0.60
MAX_EXPECTED_CALIBRATION_ERROR = 0.10

_TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
_HASH_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")


class PersonalizationScoringError(RuntimeError):
    """Raised only for a redacted scoring compatibility or storage failure."""


@dataclass(frozen=True)
class PersonalizationCandidate:
    """One original-English candidate passed to the versioned feature contract."""

    candidate_id: str
    abstract_en: str


@dataclass(frozen=True)
class PersonalizationScore:
    """A bounded model result; scores are not provider responses."""

    candidate_id: str
    predicted_interest_score: float
    rank_score: float
    confidence: float


@dataclass(frozen=True)
class PersonalizationScoringOutcome:
    """Either all candidates received validated scores or the route abstained."""

    scores: tuple[PersonalizationScore, ...] = ()
    model_version: str | None = None
    abstained_reason: str | None = None

    @property
    def scored(self) -> bool:
        return bool(self.scores) and self.abstained_reason is None


class PersonalizationScoringPort(Protocol):
    """The sole production scoring port used by daily and inactivity routes."""

    async def score(
        self,
        *,
        job: Job,
        candidates: Sequence[PersonalizationCandidate],
        consumer: str,
    ) -> PersonalizationScoringOutcome:
        """Score every supplied candidate or return one safe abstention reason."""


class PrivateModelArtifactStorage(Protocol):
    """Private durable model object storage; never a local-disk adapter."""

    async def get(self, object_key: str) -> bytes:
        """Read one private ONNX object without logging its bytes."""


class SupabasePrivateModelArtifactStorage:
    """Production-only private Supabase Storage reader for activated artifacts."""

    def __init__(self, *, base_url: str, service_key: str, bucket: str) -> None:
        if not base_url.startswith("https://") or not service_key.strip() or not bucket.strip():
            raise PersonalizationScoringError("private model Storage configuration is invalid")
        self._base_url = base_url.rstrip("/")
        self._service_key = service_key
        self._bucket = bucket

    @classmethod
    def from_environment(cls) -> "SupabasePrivateModelArtifactStorage":
        return cls(
            base_url=os.getenv("SUPABASE_URL", "").strip(),
            service_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
            bucket=os.getenv("SUPABASE_PERSONALIZATION_MODEL_BUCKET", "private-personalization-models").strip(),
        )

    async def get(self, object_key: str) -> bytes:
        headers = {"Authorization": f"Bearer {self._service_key}", "apikey": self._service_key}
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(
                f"{self._base_url}/storage/v1/object/{self._bucket}/{object_key}", headers=headers,
            )
        if response.status_code != 200 or not response.content:
            raise PersonalizationScoringError("private model artifact is unavailable")
        return response.content


@dataclass(frozen=True)
class ActivePersonalizationModel:
    """Read-only active assignment evidence scoped to the leased job owner."""

    assignment_id: UUID
    registry_id: UUID
    artifact_id: str
    artifact_version: str
    artifact_hash: str
    object_key: str
    manifest: Mapping[str, Any]
    accuracy: float | None
    expected_calibration_error: float | None

    @property
    def version_label(self) -> str:
        return f"{self.artifact_id}:{self.artifact_version}"


@dataclass(frozen=True)
class ModelFeatureContract:
    """Only the manifest contract needed to form a safe ONNX input tensor."""

    embedding_model_version: str
    input_dimension: int


class AsyncpgPersonalizationRepository:
    """Tenant/user-scoped evidence, audit, and explanation persistence."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def active_model(self, job: Job) -> ActivePersonalizationModel | None:
        row = await self._pool.fetchrow(
            """
            SELECT assignment.id AS assignment_id, registry.id AS registry_id,
                   registry.artifact_id, registry.artifact_version, registry.artifact_hash,
                   registry.object_key, registry.manifest_json,
                   (SELECT metric_value FROM model_metrics
                    WHERE model_registry_id=registry.id AND metric_name='accuracy' AND cohort='validation'
                    ORDER BY created_at DESC,id DESC LIMIT 1) AS accuracy,
                   (SELECT metric_value FROM model_metrics
                    WHERE model_registry_id=registry.id AND metric_name='expected_calibration_error'
                      AND cohort='validation'
                    ORDER BY created_at DESC,id DESC LIMIT 1) AS expected_calibration_error
            FROM model_assignments assignment
            JOIN model_registry registry ON registry.id=assignment.model_registry_id
            WHERE assignment.tenant_id=$1 AND assignment.user_id=$2 AND assignment.active=true
              AND registry.tenant_id=$1 AND registry.user_id=$2
              AND registry.lifecycle_state='active' AND registry.format='onnx'
            ORDER BY assignment.assigned_at DESC NULLS LAST, assignment.id DESC
            LIMIT 1
            """,
            job.tenant_id,
            job.user_id,
        )
        if row is None:
            return None
        manifest = _mapping(row["manifest_json"])
        return ActivePersonalizationModel(
            assignment_id=UUID(str(row["assignment_id"])),
            registry_id=UUID(str(row["registry_id"])),
            artifact_id=str(row["artifact_id"] or ""),
            artifact_version=str(row["artifact_version"] or ""),
            artifact_hash=str(row["artifact_hash"] or ""),
            object_key=str(row["object_key"] or ""),
            manifest=manifest or {},
            accuracy=_optional_float(row["accuracy"]),
            expected_calibration_error=_optional_float(row["expected_calibration_error"]),
        )

    async def labeled_day_count(self, job: Job) -> int:
        value = await self._pool.fetchval(
            """
            SELECT count(DISTINCT (COALESCE(offered_at,created_at) AT TIME ZONE 'UTC')::date)
            FROM training_examples
            WHERE tenant_id=$1 AND user_id=$2 AND deleted_at IS NULL
              AND interest_score BETWEEN 1 AND 10
            """,
            job.tenant_id,
            job.user_id,
        )
        return int(value or 0)

    async def record_abstention(
        self,
        *,
        job: Job,
        candidates: Sequence[PersonalizationCandidate],
        consumer: str,
        reason: str,
    ) -> None:
        """Persist only a redacted route reason; no raw abstract or artifact bytes."""

        if not candidates:
            return
        metadata = json.dumps({"consumer": consumer, "route": "gemini_fallback", "reason": reason})
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                for candidate in candidates:
                    await connection.execute(
                        """
                        INSERT INTO audit_log(
                            id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id
                        ) VALUES($1,$2,$3,'personalization_model_abstained','paper_candidate',$4,$5,$6::jsonb,$7)
                        """,
                        uuid4(), job.tenant_id, job.user_id, candidate.candidate_id, reason, metadata,
                        job.correlation_id,
                    )

    async def record_scores(
        self,
        *,
        job: Job,
        consumer: str,
        model: ActivePersonalizationModel,
        contract: ModelFeatureContract,
        candidates: Sequence[PersonalizationCandidate],
        scores: Sequence[PersonalizationScore],
        feature_vectors: Mapping[str, tuple[float, ...]],
        scored_at: datetime,
    ) -> None:
        """Persist bounded score and same-user explanation evidence atomically per call."""

        by_candidate = {candidate.candidate_id: candidate for candidate in candidates}
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                for score in scores:
                    candidate = by_candidate[score.candidate_id]
                    vector = feature_vectors[candidate.candidate_id]
                    references = await self._nearest_explanations(
                        connection=connection,
                        job=job,
                        embedding_model_version=contract.embedding_model_version,
                        vector=vector,
                        dimension=contract.input_dimension,
                        scored_at=scored_at,
                    )
                    metadata = json.dumps(
                        {
                            "consumer": consumer,
                            "route": "personalization_model",
                            "model_version": model.version_label,
                            "artifact_hash": model.artifact_hash,
                            "predicted_interest_score": score.predicted_interest_score,
                            "rank_score": score.rank_score,
                            "confidence": score.confidence,
                            "input": "original_english_abstract",
                        }
                    )
                    await connection.execute(
                        """
                        INSERT INTO audit_log(
                            id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id
                        ) VALUES($1,$2,$3,'personalization_model_scored','paper_candidate',$4,
                                 'validated ONNX score',$5::jsonb,$6)
                        """,
                        uuid4(), job.tenant_id, job.user_id, candidate.candidate_id, metadata,
                        job.correlation_id,
                    )
                    await connection.execute(
                        """
                        INSERT INTO score_explanations(
                            id,tenant_id,user_id,paper_revision_id,model_registry_id,explanation_json,expires_at
                        )
                        SELECT $1,$2,$3,$4,$5,$6::jsonb,now()+interval '90 days'
                        WHERE NOT EXISTS (
                            SELECT 1 FROM score_explanations
                            WHERE tenant_id=$2 AND user_id=$3 AND paper_revision_id=$4
                              AND model_registry_id=$5
                        )
                        """,
                        uuid4(), job.tenant_id, job.user_id, candidate.candidate_id, model.registry_id,
                        json.dumps({"references": references}),
                    )

    async def _nearest_explanations(
        self,
        *,
        connection: Any,
        job: Job,
        embedding_model_version: str,
        vector: tuple[float, ...],
        dimension: int,
        scored_at: datetime,
    ) -> list[dict[str, object]]:
        rows = await connection.fetch(
            """
            SELECT example.paper_revision_id,example.label_source,
                   1 - (embedding.vector <=> $4::vector) AS similarity
            FROM training_examples example
            JOIN embeddings embedding
              ON embedding.tenant_id=example.tenant_id AND embedding.user_id=example.user_id
             AND embedding.paper_revision_id=example.paper_revision_id
             AND embedding.embedding_model_version=$3
            WHERE example.tenant_id=$1 AND example.user_id=$2 AND example.deleted_at IS NULL
              AND example.interest_score BETWEEN 1 AND 10
              AND embedding.dimension=$5
              AND COALESCE(example.offered_at,example.created_at) <= $6
            ORDER BY embedding.vector <=> $4::vector,example.id
            LIMIT $7
            """,
            job.tenant_id,
            job.user_id,
            embedding_model_version,
            _vector_literal(vector),
            dimension,
            scored_at,
            MAX_EXPLANATION_REFERENCES,
        )
        references: list[dict[str, object]] = []
        for row in rows:
            similarity = _optional_float(row["similarity"])
            if similarity is None or not math.isfinite(similarity):
                continue
            references.append(
                {
                    "paper_revision_id": str(row["paper_revision_id"]),
                    "similarity": round(max(-1.0, min(1.0, similarity)), 6),
                    "label_source": str(row["label_source"] or "unknown"),
                }
            )
        return references[:MAX_EXPLANATION_REFERENCES]


class SelfHostedEnglishAbstractEmbedding:
    """A versioned local token-hash embedding with no network or provider call."""

    version = SELF_HOSTED_EMBEDDING_MODEL_VERSION
    dimension = SELF_HOSTED_EMBEDDING_DIMENSION

    def embed(self, abstract_en: str) -> tuple[float, ...]:
        tokens = _TOKEN_PATTERN.findall(abstract_en.casefold())
        if not tokens:
            raise PersonalizationScoringError("original English abstract has no usable tokens")
        values = [0.0] * self.dimension
        grams = tokens + [f"{left}_{right}" for left, right in zip(tokens, tokens[1:])]
        for gram in grams:
            digest = sha256(f"{self.version}\x00{gram}".encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimension
            values[index] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(value * value for value in values))
        if not math.isfinite(norm) or norm == 0.0:
            raise PersonalizationScoringError("original English abstract produced no embedding")
        return tuple(value / norm for value in values)


class AsyncpgEnglishEmbeddingCache:
    """PostgreSQL cache that recomputes only after original text or model version changes."""

    def __init__(self, pool: Any, embedder: SelfHostedEnglishAbstractEmbedding) -> None:
        self._pool = pool
        self._embedder = embedder

    async def vector_for(
        self,
        *,
        job: Job,
        candidate: PersonalizationCandidate,
        embedding_model_version: str,
        expected_dimension: int,
    ) -> tuple[float, ...] | None:
        if (
            embedding_model_version != self._embedder.version
            or expected_dimension != self._embedder.dimension
        ):
            return None
        source_hash = "sha256:" + sha256(candidate.abstract_en.encode("utf-8")).hexdigest()
        cached = await self._pool.fetchval(
            """
            SELECT vector::text FROM embeddings
            WHERE tenant_id=$1 AND user_id=$2 AND paper_revision_id=$3
              AND embedding_model_version=$4 AND source_hash=$5 AND dimension=$6
            """,
            job.tenant_id,
            job.user_id,
            candidate.candidate_id,
            embedding_model_version,
            source_hash,
            expected_dimension,
        )
        if cached is not None:
            return _parse_vector(cached, expected_dimension)

        vector = self._embedder.embed(candidate.abstract_en)
        row = await self._pool.fetchrow(
            """
            INSERT INTO embeddings(
                id,tenant_id,user_id,paper_revision_id,embedding_model_version,dimension,vector,source_hash
            ) VALUES($1,$2,$3,$4,$5,$6,$7::vector,$8)
            ON CONFLICT (user_id,paper_revision_id,embedding_model_version) DO UPDATE
              SET dimension=EXCLUDED.dimension,vector=EXCLUDED.vector,source_hash=EXCLUDED.source_hash,
                  updated_at=now(),version=embeddings.version+1
              WHERE embeddings.tenant_id=$2
            RETURNING vector::text
            """,
            uuid4(),
            job.tenant_id,
            job.user_id,
            candidate.candidate_id,
            embedding_model_version,
            expected_dimension,
            _vector_literal(vector),
            source_hash,
        )
        if row is None:
            return None
        return _parse_vector(row["vector"], expected_dimension)


@dataclass(frozen=True)
class _LoadedOnnxModel:
    session: ort.InferenceSession
    input_name: str
    output_name: str
    input_dimension: int

    def infer(self, features: Sequence[tuple[float, ...]]) -> tuple[float, ...]:
        matrix = np.asarray(features, dtype=np.float32)
        if matrix.shape != (len(features), self.input_dimension):
            raise PersonalizationScoringError("ONNX input tensor shape is invalid")
        try:
            output = self.session.run([self.output_name], {self.input_name: matrix})[0]
        except Exception as exc:
            raise PersonalizationScoringError("ONNX inference failed") from exc
        values = np.asarray(output)
        if values.shape != (len(features), 1):
            raise PersonalizationScoringError("ONNX output tensor shape is invalid")
        result = tuple(float(value) for value in values[:, 0])
        if not all(math.isfinite(value) for value in result):
            raise PersonalizationScoringError("ONNX output contains a non-finite score")
        return result


class BoundedOnnxModelLoader:
    """Small LRU cache keyed by immutable assignment and artifact-hash evidence."""

    def __init__(self, storage: PrivateModelArtifactStorage) -> None:
        self._storage = storage
        self._models: OrderedDict[str, _LoadedOnnxModel] = OrderedDict()

    async def load(self, *, model: ActivePersonalizationModel, contract: ModelFeatureContract) -> _LoadedOnnxModel:
        cache_key = f"{model.assignment_id}:{model.artifact_hash}"
        cached = self._models.get(cache_key)
        if cached is not None:
            self._models.move_to_end(cache_key)
            return cached
        payload = await self._storage.get(model.object_key)
        if "sha256:" + sha256(payload).hexdigest() != model.artifact_hash:
            raise PersonalizationScoringError("active model artifact hash does not match assignment evidence")
        try:
            session = ort.InferenceSession(payload, providers=["CPUExecutionProvider"])
        except Exception as exc:
            raise PersonalizationScoringError("active model is incompatible with ONNX Runtime") from exc
        inputs, outputs = session.get_inputs(), session.get_outputs()
        if len(inputs) != 1 or len(outputs) != 1:
            raise PersonalizationScoringError("active model must have exactly one input and output")
        input_meta, output_meta = inputs[0], outputs[0]
        if (
            input_meta.type != "tensor(float)"
            or output_meta.type != "tensor(float)"
            or _last_dimension(input_meta.shape) != contract.input_dimension
            or _last_dimension(output_meta.shape) != 1
        ):
            raise PersonalizationScoringError("active model tensor contract is incompatible")
        loaded = _LoadedOnnxModel(
            session=session,
            input_name=input_meta.name,
            output_name=output_meta.name,
            input_dimension=contract.input_dimension,
        )
        self._models[cache_key] = loaded
        self._models.move_to_end(cache_key)
        while len(self._models) > MAX_LOADED_MODELS:
            self._models.popitem(last=False)
        return loaded


class PersonalizationScoringService:
    """One bounded scorer shared by daily model-only and inactivity pre-ranking."""

    def __init__(
        self,
        *,
        repository: AsyncpgPersonalizationRepository,
        embedding_cache: AsyncpgEnglishEmbeddingCache,
        model_loader: BoundedOnnxModelLoader,
    ) -> None:
        self._repository = repository
        self._embedding_cache = embedding_cache
        self._model_loader = model_loader

    @classmethod
    def production(cls, pool: Any) -> "PersonalizationScoringService":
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
            raw_scores = loaded.infer(tuple(feature_vectors[candidate.candidate_id] for candidate in candidates))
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
        try:
            await self._repository.record_abstention(
                job=job, candidates=candidates, consumer=consumer, reason=reason,
            )
        except Exception:
            # An audit write outage cannot turn an abstention into an unsafe score.
            pass
        return PersonalizationScoringOutcome(abstained_reason=reason)


def _feature_contract(
    model: ActivePersonalizationModel,
) -> tuple[ModelFeatureContract | None, str | None]:
    manifest = model.manifest
    input_dimension = _positive_int(manifest.get("input_dimension"))
    output_dimension = _positive_int(manifest.get("output_dimension"))
    embedding_model_version = manifest.get("embedding_model_version")
    if (
        manifest.get("input_schema_version") != FEATURE_SCHEMA_VERSION
        or manifest.get("output_schema_version") != OUTPUT_SCHEMA_VERSION
        or manifest.get("format") != "onnx"
        or manifest.get("sha256") != model.artifact_hash
        or not isinstance(embedding_model_version, str)
        or input_dimension is None
        or output_dimension != 1
        or not _HASH_PATTERN.fullmatch(model.artifact_hash)
    ):
        return None, "model_contract_invalid"
    if embedding_model_version != SELF_HOSTED_EMBEDDING_MODEL_VERSION:
        return None, "embedding_model_version_unavailable"
    if input_dimension != SELF_HOSTED_EMBEDDING_DIMENSION:
        return None, "embedding_dimension_unavailable"
    return ModelFeatureContract(embedding_model_version=embedding_model_version, input_dimension=input_dimension), None


def _bounded_scores(
    candidates: Sequence[PersonalizationCandidate],
    raw_scores: Sequence[float],
    accuracy: float | None,
) -> tuple[PersonalizationScore, ...]:
    if len(raw_scores) != len(candidates):
        raise PersonalizationScoringError("ONNX output count is invalid")
    bounded = tuple(max(1.0, min(10.0, float(value))) for value in raw_scores)
    lowest, highest = min(bounded), max(bounded)
    confidence = max(0.0, min(1.0, accuracy if accuracy is not None else 0.0))
    return tuple(
        PersonalizationScore(
            candidate_id=candidate.candidate_id,
            predicted_interest_score=round(value, 6),
            rank_score=round((value - lowest) / (highest - lowest), 6) if highest > lowest else 1.0,
            confidence=round(confidence, 6),
        )
        for candidate, value in zip(candidates, bounded)
    )


def _mapping(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    return dict(value) if isinstance(value, Mapping) else None


def _optional_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None
    return converted if math.isfinite(converted) else None


def _positive_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _last_dimension(shape: Sequence[Any]) -> int | None:
    if not shape:
        return None
    return _positive_int(shape[-1])


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(format(value, ".9g") for value in vector) + "]"


def _parse_vector(value: Any, expected_dimension: int) -> tuple[float, ...] | None:
    if isinstance(value, str):
        normalized = value.strip().removeprefix("[").removesuffix("]")
        parts = [] if not normalized else normalized.split(",")
    elif isinstance(value, Sequence):
        parts = list(value)
    else:
        return None
    if len(parts) != expected_dimension:
        return None
    parsed = tuple(_optional_float(part) for part in parts)
    if any(item is None for item in parsed):
        return None
    vector = tuple(float(item) for item in parsed if item is not None)
    return vector if all(math.isfinite(item) for item in vector) else None


__all__ = [
    "AsyncpgEnglishEmbeddingCache",
    "AsyncpgPersonalizationRepository",
    "BoundedOnnxModelLoader",
    "PersonalizationCandidate",
    "PersonalizationScore",
    "PersonalizationScoringOutcome",
    "PersonalizationScoringPort",
    "PersonalizationScoringService",
    "SelfHostedEnglishAbstractEmbedding",
    "SupabasePrivateModelArtifactStorage",
]
