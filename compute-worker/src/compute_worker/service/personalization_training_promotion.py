"""Mixin registrasi, metrik, dan promosi kandidat model personalisasi pada asyncpg."""

from __future__ import annotations

import json
from typing import Any, Mapping
from uuid import UUID, uuid4

from compute_worker.domain.job import Job
from compute_worker.domain.personalization_training import (
    PersonalizationTrainingError,
    TrainedCandidate,
)
from compute_worker.service.personalization_scoring_types import (
    FEATURE_SCHEMA_VERSION,
    OUTPUT_SCHEMA_VERSION,
)


ARTIFACT_ID = "personalization-linear"
RUNTIME_VERSION = "onnxruntime-1.20"
MATERIALIZED_COHORT = "validation"


class PersonalizationTrainingPromotionMixin:
    """Operasi registrasi kandidat, metrik evaluasi, aktivasi, dan audit promosi."""

    async def _resolve_registry(
        self,
        *,
        connection: Any,
        job: Job,
        candidate: TrainedCandidate,
        artifact_version: str,
        manifest: Mapping[str, object],
        manifest_hash: str,
        object_key: str,
        correlation_id: UUID,
    ) -> UUID:
        """Mengambil registry model yang dipakai untuk promosi hasil pelatihan."""
        existing = await connection.fetchrow(
            "SELECT id, tenant_id, user_id FROM model_registry WHERE artifact_hash=$1",
            candidate.artifact_hash,
        )
        if existing is not None:
            if str(existing["tenant_id"]) != str(job.tenant_id) or str(existing["user_id"]) != str(job.user_id):
                raise PersonalizationTrainingError("artifact hash collides with another owner")
            return UUID(str(existing["id"]))
        row = await connection.fetchrow(
            """
            INSERT INTO model_registry(
                id,tenant_id,user_id,artifact_id,artifact_version,format,artifact_hash,manifest_json,
                input_schema_version,output_schema_version,runtime_version,lifecycle_state,metrics_ref,
                object_key,manifest_hash,byte_size,validated_at,created_at,updated_at,version
            ) VALUES($1,$2,$3,$4,$5,'onnx',$6,$7::jsonb,$8,$9,$10,'registered',$11,$12,$13,$14,now(),now(),now(),1)
            RETURNING id
            """,
            uuid4(),
            job.tenant_id,
            job.user_id,
            ARTIFACT_ID,
            artifact_version,
            candidate.artifact_hash,
            json.dumps(dict(manifest), sort_keys=True),
            FEATURE_SCHEMA_VERSION,
            OUTPUT_SCHEMA_VERSION,
            RUNTIME_VERSION,
            candidate.metrics.evaluation_ref,
            object_key,
            manifest_hash,
            len(candidate.payload),
        )
        await self._audit(
            connection,
            job=job,
            registry_id=row["id"],
            event="model.registered",
            reason="system_training_cycle",
            metadata={
                "artifact_hash": candidate.artifact_hash,
                "dataset_hash": candidate.dataset.source_hash,
                "sample_count": candidate.metrics.sample_count,
            },
            correlation_id=correlation_id,
        )
        return UUID(str(row["id"]))

    async def _record_metrics(self, connection: Any, *, registry_id: UUID, candidate: TrainedCandidate) -> None:
        """Menyimpan metrik evaluasi model personalisasi pada audit pelatihan."""
        metrics = (
            ("accuracy", candidate.metrics.accuracy),
            ("precision_at_k", candidate.metrics.precision_at_k),
            ("expected_calibration_error", candidate.metrics.expected_calibration_error),
        )
        for name, value in metrics:
            await connection.execute(
                """
                INSERT INTO model_metrics(
                    id,model_registry_id,metric_name,metric_value,cohort,sample_count,evaluation_ref,
                    created_at,updated_at,version
                ) VALUES($1,$2,$3,$4,$5,$6,$7,now(),now(),1)
                ON CONFLICT (model_registry_id,metric_name,cohort) DO UPDATE
                  SET metric_value=EXCLUDED.metric_value, sample_count=EXCLUDED.sample_count,
                      evaluation_ref=EXCLUDED.evaluation_ref, updated_at=now(), version=model_metrics.version+1
                """,
                uuid4(),
                registry_id,
                name,
                float(value),
                MATERIALIZED_COHORT,
                candidate.metrics.sample_count,
                candidate.metrics.evaluation_ref,
            )

    async def _activate(
        self, connection: Any, *, job: Job, registry_id: UUID, candidate: TrainedCandidate, correlation_id: UUID
    ) -> str:
        """Mengaktifkan model hasil pelatihan yang telah melewati gate promosi."""
        current = await connection.fetchrow(
            """
            SELECT id, model_registry_id, version FROM model_assignments
            WHERE tenant_id=$1 AND user_id=$2 AND active=true FOR UPDATE
            """,
            job.tenant_id,
            job.user_id,
        )
        if current is not None and UUID(str(current["model_registry_id"])) == registry_id:
            return "active"
        if current is not None:
            await connection.execute(
                "UPDATE model_assignments SET active=false, updated_at=now(), version=version+1 WHERE id=$1",
                current["id"],
            )
            await connection.execute(
                "UPDATE model_registry SET lifecycle_state='rolled_back', updated_at=now(), version=version+1 WHERE id=$1",
                current["model_registry_id"],
            )
        await connection.execute(
            """
            INSERT INTO model_assignments(id,tenant_id,user_id,model_registry_id,assigned_at,active,previous_model_id,reason)
            VALUES($1,$2,$3,$4,now(),true,$5,'scheduled_retraining')
            """,
            uuid4(),
            job.tenant_id,
            job.user_id,
            registry_id,
            current["model_registry_id"] if current is not None else None,
        )
        await connection.execute(
            "UPDATE model_registry SET lifecycle_state='active', updated_at=now(), version=version+1 WHERE id=$1",
            registry_id,
        )
        await self._audit(
            connection,
            job=job,
            registry_id=registry_id,
            event="model.activated",
            reason="BIZ-016 gate passed",
            metadata={
                "artifact_hash": candidate.artifact_hash,
                "dataset_hash": candidate.dataset.source_hash,
                "accuracy": candidate.metrics.accuracy,
                "precision_at_k": candidate.metrics.precision_at_k,
                "expected_calibration_error": candidate.metrics.expected_calibration_error,
                "sample_count": candidate.metrics.sample_count,
                "labeled_day_count": candidate.dataset.labeled_day_count,
                "label_source_breakdown": dict(candidate.metrics.label_source_breakdown),
            },
            correlation_id=correlation_id,
        )
        return "active"

    async def _reject(
        self, connection: Any, *, job: Job, registry_id: UUID, candidate: TrainedCandidate, correlation_id: UUID
    ) -> str:
        """Mencatat penolakan kandidat model tanpa mengganti model aktif."""
        await connection.execute(
            "UPDATE model_registry SET lifecycle_state='rejected', updated_at=now(), version=version+1 WHERE id=$1",
            registry_id,
        )
        await self._audit(
            connection,
            job=job,
            registry_id=registry_id,
            event="model.rejected",
            reason="BIZ-016 gate not met",
            metadata={
                "artifact_hash": candidate.artifact_hash,
                "dataset_hash": candidate.dataset.source_hash,
                "accuracy": candidate.metrics.accuracy,
                "expected_calibration_error": candidate.metrics.expected_calibration_error,
                "sample_count": candidate.metrics.sample_count,
                "labeled_day_count": candidate.dataset.labeled_day_count,
            },
            correlation_id=correlation_id,
        )
        return "rejected"

    async def _audit(
        self,
        connection: Any,
        *,
        job: Job,
        registry_id: Any,
        event: str,
        reason: str,
        metadata: Mapping[str, Any],
        correlation_id: UUID,
    ) -> None:
        """Mencatat hasil promosi pelatihan beserta metadata evaluasi yang diizinkan."""
        await connection.execute(
            """
            INSERT INTO audit_log(
                id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id,
                created_at,updated_at,version
            ) VALUES($1,$2,$3,$4,'personalization_model',$5,$6,$7::jsonb,$8,now(),now(),1)
            """,
            uuid4(),
            job.tenant_id,
            job.user_id,
            event,
            None if registry_id is None else str(registry_id),
            reason,
            json.dumps(dict(metadata)),
            correlation_id,
        )


__all__ = [
    "ARTIFACT_ID",
    "MATERIALIZED_COHORT",
    "PersonalizationTrainingPromotionMixin",
    "RUNTIME_VERSION",
]
