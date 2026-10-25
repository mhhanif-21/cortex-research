"""Storage privat model dan repositori evidence untuk personalization scoring."""

from __future__ import annotations

from datetime import datetime
import json
import math
import os
from typing import Any, Mapping, Sequence
from uuid import UUID, uuid4

import httpx

from compute_worker.domain.job import Job
from compute_worker.service.personalization_scoring_types import (
    MAX_EXPLANATION_REFERENCES,
    ActivePersonalizationModel,
    ModelFeatureContract,
    PersonalizationCandidate,
    PersonalizationScore,
    PersonalizationScoringError,
)
from compute_worker.service.personalization_scoring_utils import (
    _mapping,
    _optional_float,
    _vector_literal,
)


class SupabasePrivateModelArtifactStorage:
    """Production-only private Supabase Storage reader for activated artifacts."""

    def __init__(self, *, base_url: str, service_key: str, bucket: str) -> None:
        """Mengikat base_url, service_key, bucket untuk operasi SupabasePrivateModelArtifactStorage."""
        if not base_url.startswith("https://") or not service_key.strip() or not bucket.strip():
            raise PersonalizationScoringError("private model Storage configuration is invalid")
        self._base_url = base_url.rstrip("/")
        self._service_key = service_key
        self._bucket = bucket

    @classmethod
    def from_environment(cls) -> "SupabasePrivateModelArtifactStorage":
        """Membangun penyimpanan artefak model di Supabase dari environment."""
        return cls(
            base_url=os.getenv("SUPABASE_URL", "").strip(),
            service_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
            bucket=os.getenv("SUPABASE_PERSONALIZATION_MODEL_BUCKET", "private-personalization-models").strip(),
        )

    async def get(self, object_key: str) -> bytes:
        """Mengunduh artefak model privat dari bucket penyimpanan Supabase."""
        headers = {"Authorization": f"Bearer {self._service_key}", "apikey": self._service_key}
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(
                f"{self._base_url}/storage/v1/object/{self._bucket}/{object_key}", headers=headers,
            )
        if response.status_code != 200 or not response.content:
            raise PersonalizationScoringError("private model artifact is unavailable")
        return response.content

    async def put(self, object_key: str, payload: bytes) -> None:
        """Menyimpan byte ONNX immutable; duplikat kunci bersifat idempoten."""

        headers = {
            **{"Authorization": f"Bearer {self._service_key}", "apikey": self._service_key},
            "Content-Type": "application/onnx",
            "x-upsert": "false",
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{self._base_url}/storage/v1/object/{self._bucket}/{object_key}",
                headers=headers,
                content=payload,
            )
        if response.status_code not in {200, 201, 409}:
            raise PersonalizationScoringError("private model artifact upload did not succeed")


class AsyncpgPersonalizationRepository:
    """Tenant/user-scoped evidence, audit, and explanation persistence."""

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgPersonalizationRepository."""
        self._pool = pool

    async def active_model(self, job: Job) -> ActivePersonalizationModel | None:
        """Mengambil model personalisasi aktif beserta metadata registrasinya."""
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
        """Menghitung jumlah hari unik yang memiliki contoh pelatihan."""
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
                await connection.execute(
                    """
                    INSERT INTO audit_log(
                        id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id
                    )
                    SELECT item.id,$1,$2,'personalization_model_abstained','paper_candidate',
                           item.entity_id,$3,$4::jsonb,$5
                    FROM unnest($6::uuid[],$7::text[]) AS item(id,entity_id)
                    """,
                    job.tenant_id, job.user_id, reason, metadata, job.correlation_id,
                    [uuid4() for _ in candidates],
                    [candidate.candidate_id for candidate in candidates],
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
                audit_rows: list[tuple] = []
                explanation_rows: list[tuple] = []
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
                    audit_rows.append(
                        (uuid4(), job.tenant_id, job.user_id, candidate.candidate_id, metadata, job.correlation_id)
                    )
                    explanation_rows.append(
                        (uuid4(), job.tenant_id, job.user_id, candidate.candidate_id, model.registry_id,
                         json.dumps({"references": references}))
                    )
                await connection.executemany(
                    """
                    INSERT INTO audit_log(
                        id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id
                    ) VALUES($1,$2,$3,'personalization_model_scored','paper_candidate',$4,
                             'validated ONNX score',$5::jsonb,$6)
                    """,
                    audit_rows,
                )
                await connection.executemany(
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
                    explanation_rows,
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
        """Membaca contoh terdekat untuk penjelasan skor dengan batas scope pemilik."""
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
