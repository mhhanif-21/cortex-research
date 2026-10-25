"""Repositori asyncpg untuk dataset latih, registrasi kandidat, dan promosi model."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from hashlib import sha256
from typing import Any, Mapping
from uuid import UUID

from compute_worker.domain.job import Job
from compute_worker.domain.personalization_training import (
    TRAINING_CYCLE_DAYS,
    TRAINING_JOB_TYPE,
    TrainedCandidate,
)
from compute_worker.repository.job_enqueue import enqueue_job
from compute_worker.service.personalization_scoring_types import (
    FEATURE_SCHEMA_VERSION,
    OUTPUT_SCHEMA_VERSION,
    SELF_HOSTED_EMBEDDING_DIMENSION,
    SELF_HOSTED_EMBEDDING_MODEL_VERSION,
)
from compute_worker.service.personalization_training_promotion import (
    ARTIFACT_ID,
    PersonalizationTrainingPromotionMixin,
)


class AsyncpgPersonalizationTrainingRepository(PersonalizationTrainingPromotionMixin):
    """Query dataset terisolasi owner dan promosi kandidat model secara atomik."""

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgPersonalizationTrainingRepository."""
        self._pool = pool

    async def fetch_candidate_rows(
        self, *, job: Job, embedding_model_version: str, dimension: int
    ) -> list[Mapping[str, Any]]:
        """Mengambil baris latih beserta vektor embedding asli untuk validasi kualitas."""

        rows = await self._pool.fetch(
            """
            SELECT example.id AS example_id, example.paper_revision_id, example.interest_score,
                   example.label_source, example.abstract_text_hash,
                   COALESCE(example.offered_at, example.created_at) AS offered_at,
                   embedding.vector::text AS vector_text, embedding.source_hash AS embedding_source_hash
            FROM training_examples example
            LEFT JOIN embeddings embedding
              ON embedding.tenant_id=example.tenant_id AND embedding.user_id=example.user_id
             AND embedding.paper_revision_id=example.paper_revision_id
             AND embedding.embedding_model_version=$3 AND embedding.dimension=$4
            WHERE example.tenant_id=$1 AND example.user_id=$2 AND example.deleted_at IS NULL
            ORDER BY COALESCE(example.offered_at, example.created_at), example.id
            """,
            job.tenant_id,
            job.user_id,
            embedding_model_version,
            dimension,
        )
        return [dict(row) for row in rows]

    async def count_deleted_examples(self, *, job: Job) -> int:
        """Menghitung baris terhapus sebagai temuan kualitas pada snapshot."""

        value = await self._pool.fetchval(
            "SELECT count(*) FROM training_examples WHERE tenant_id=$1 AND user_id=$2 AND deleted_at IS NOT NULL",
            job.tenant_id,
            job.user_id,
        )
        return int(value or 0)

    async def register_and_promote(
        self, *, job: Job, candidate: TrainedCandidate, object_key: str, correlation_id: UUID
    ) -> tuple[UUID, str]:
        """Mendaftarkan kandidat dan mempromosikannya hanya saat gerbang BIZ-016 lulus."""

        manifest = self._manifest(candidate)
        manifest_json = json.dumps(manifest, sort_keys=True)
        manifest_hash = "sha256:" + sha256(manifest_json.encode("utf-8")).hexdigest()
        artifact_version = f"1.0.0-{candidate.dataset.source_hash.removeprefix('sha256:')[:12]}"
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                registry_id = await self._resolve_registry(
                    connection=connection,
                    job=job,
                    candidate=candidate,
                    artifact_version=artifact_version,
                    manifest=manifest,
                    manifest_hash=manifest_hash,
                    object_key=object_key,
                    correlation_id=correlation_id,
                )
                await self._record_metrics(connection, registry_id=registry_id, candidate=candidate)
                if candidate.promotion_ready:
                    state = await self._activate(
                        connection, job=job, registry_id=registry_id, candidate=candidate,
                        correlation_id=correlation_id,
                    )
                else:
                    state = await self._reject(
                        connection, job=job, registry_id=registry_id, candidate=candidate,
                        correlation_id=correlation_id,
                    )
        return registry_id, state

    async def schedule_next_cycle(
        self, *, job: Job, now: datetime | None = None, correlation_id: UUID | None = None
    ) -> datetime:
        """Menjadwalkan siklus latih berikutnya secara idempoten sekali per tanggal."""

        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        target = current + timedelta(days=TRAINING_CYCLE_DAYS)
        await enqueue_job(
            self._pool,
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            job_type=TRAINING_JOB_TYPE,
            business_key=f"{TRAINING_JOB_TYPE}:{target.date().isoformat()}",
            payload_ref=f"postgres://{TRAINING_JOB_TYPE}/{target.date().isoformat()}",
            next_attempt_at=target,
            correlation_id=correlation_id or job.correlation_id,
            conflict="reschedule",
        )
        return target

    async def record_skip(self, *, job: Job, reason: str, correlation_id: UUID) -> None:
        """Mencatat siklus yang dilewati tanpa mengubah model aktif."""

        await self._audit(
            self._pool,
            job=job,
            registry_id=None,
            event="model.training_skipped",
            reason=reason,
            metadata={"reason": reason},
            correlation_id=correlation_id,
        )

    def _manifest(self, candidate: TrainedCandidate) -> dict[str, object]:
        """Membangun manifest model dari hasil pelatihan dan metadata kontrak fiturnya."""
        return {
            "artifact_id": ARTIFACT_ID,
            "artifact_version": f"1.0.0-{candidate.dataset.source_hash.removeprefix('sha256:')[:12]}",
            "format": "onnx",
            "sha256": candidate.artifact_hash,
            "input_schema_version": FEATURE_SCHEMA_VERSION,
            "output_schema_version": OUTPUT_SCHEMA_VERSION,
            "embedding_model_version": SELF_HOSTED_EMBEDDING_MODEL_VERSION,
            "input_dimension": SELF_HOSTED_EMBEDDING_DIMENSION,
            "output_dimension": 1,
            "training_dataset_id": candidate.dataset.dataset_id,
            "training_cutoff_at": candidate.dataset.cutoff_at.isoformat(),
            "metrics_ref": candidate.metrics.evaluation_ref,
        }


def training_object_key(*, tenant_id: UUID, user_id: UUID, artifact_hash: str) -> str:
    """Membentuk object key privat immutable dari hash artefak tervalidasi."""

    return f"tenants/{tenant_id}/users/{user_id}/models/{artifact_hash.removeprefix('sha256:')}.onnx"


__all__ = [
    "ARTIFACT_ID",
    "AsyncpgPersonalizationTrainingRepository",
    "training_object_key",
]
