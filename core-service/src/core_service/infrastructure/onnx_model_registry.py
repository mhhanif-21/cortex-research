"""Registry persisten, audit, dan adapter penunjuk aktif atomik untuk model ONNX."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

from contracts.api.v1.onnx_models import OnnxModelManifest, OnnxModelMetrics, OnnxModelStatus
from core_service.infrastructure.onnx_model_artifact import (
    _MODEL_STATES,
    _manifest_hash,
    _scope_uuid,
    ModelArtifactConflictError,
    ModelArtifactError,
    StoredModelArtifact,
)


class AsyncpgModelArtifactRepository:
    """Durable registry, audit, and atomic active-pointer adapter scoped per owner."""

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgModelArtifactRepository."""
        self._pool = pool

    async def create_quarantined(
        self, *, tenant_id: str, user_id: str, manifest: OnnxModelManifest, metrics: OnnxModelMetrics,
        object_key: str, byte_size: int, correlation_id: UUID,
    ) -> StoredModelArtifact:
        """Persist immutable quarantine metadata before graph validation can promote it."""

        tenant, user = _scope_uuid(tenant_id), _scope_uuid(user_id)
        manifest_hash = _manifest_hash(manifest, metrics)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """INSERT INTO model_registry
                       (id, tenant_id, user_id, artifact_id, artifact_version, format, artifact_hash,
                        manifest_json, input_schema_version, output_schema_version, runtime_version,
                        lifecycle_state, metrics_ref, object_key, manifest_hash, byte_size)
                       VALUES ($1,$2,$3,$4,$5,'onnx',$6,$7::jsonb,$8,$9,$10,'quarantined',$11,$12,$13,$14)
                       ON CONFLICT (tenant_id,user_id,artifact_id,artifact_version)
                       DO UPDATE SET updated_at=model_registry.updated_at
                       RETURNING id, lifecycle_state""",
                    uuid4(), tenant, user, manifest.artifact_id, manifest.artifact_version, manifest.sha256,
                    json.dumps(manifest.model_dump(mode="json")), manifest.input_schema_version,
                    manifest.output_schema_version, manifest.runtime, manifest.metrics_ref, object_key,
                    manifest_hash, byte_size,
                )
                await self._audit(conn, tenant, user, row["id"], "model.quarantined", correlation_id, manifest.sha256)
        return StoredModelArtifact(row["id"], tenant, user, manifest.artifact_id, manifest.artifact_version, object_key, manifest, metrics, str(row["lifecycle_state"]))

    async def mark_validation(
        self, artifact: StoredModelArtifact, *, valid: bool, correlation_id: UUID
    ) -> StoredModelArtifact:
        """Retain a validated or rejected immutable result without exposing validation internals."""

        target = "validated" if valid else "rejected"
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """UPDATE model_registry SET lifecycle_state=$1, validated_at=now(), updated_at=now(), version=version+1
                       WHERE id=$2 AND tenant_id=$3 AND user_id=$4 AND lifecycle_state='quarantined'
                       RETURNING lifecycle_state""",
                    target, artifact.registry_id, artifact.tenant_id, artifact.user_id,
                )
                if row is None:
                    raise ModelArtifactConflictError("model artifact state changed during validation")
                if valid:
                    await conn.executemany(
                        """INSERT INTO model_metrics(id,model_registry_id,metric_name,metric_value,cohort,sample_count,evaluation_ref)
                           VALUES($1,$2,$3,$4,'validation',$5,$6) ON CONFLICT (model_registry_id,metric_name,cohort) DO NOTHING""",
                        [
                            (uuid4(), artifact.registry_id, "accuracy", artifact.metrics.accuracy, artifact.metrics.sample_count, artifact.metrics.evaluation_ref),
                            (uuid4(), artifact.registry_id, "precision_at_k", artifact.metrics.precision_at_k, artifact.metrics.sample_count, artifact.metrics.evaluation_ref),
                            (uuid4(), artifact.registry_id, "expected_calibration_error", artifact.metrics.expected_calibration_error, artifact.metrics.sample_count, artifact.metrics.evaluation_ref),
                        ],
                    )
                await self._audit(conn, artifact.tenant_id, artifact.user_id, artifact.registry_id, f"model.{target}", correlation_id, artifact.manifest.sha256)
                if valid:
                    await conn.execute("UPDATE model_registry SET lifecycle_state='registered',updated_at=now(),version=version+1 WHERE id=$1", artifact.registry_id)
                    await self._audit(conn, artifact.tenant_id, artifact.user_id, artifact.registry_id, "model.registered", correlation_id, artifact.manifest.sha256)
                    target = "registered"
        return StoredModelArtifact(**{**artifact.__dict__, "lifecycle_state": target})

    async def get_artifact(self, *, tenant_id: str, user_id: str, artifact_id: str, artifact_version: str) -> StoredModelArtifact:
        """Return one scoped registry row, never a cross-owner candidate."""

        tenant, user = _scope_uuid(tenant_id), _scope_uuid(user_id)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """SELECT id, object_key, manifest_json, lifecycle_state FROM model_registry
                   WHERE tenant_id=$1 AND user_id=$2 AND artifact_id=$3 AND artifact_version=$4""",
                tenant, user, artifact_id, artifact_version,
            )
            metric_rows = await conn.fetch(
                "SELECT metric_name,metric_value,sample_count,evaluation_ref FROM model_metrics WHERE model_registry_id=$1",
                row["id"] if row else UUID(int=0),
            )
        if row is None:
            raise ModelArtifactError("model artifact was not found")
        metrics = {str(value["metric_name"]): value for value in metric_rows}
        try:
            raw_manifest = row["manifest_json"]
            manifest = OnnxModelManifest.model_validate_json(raw_manifest) if isinstance(raw_manifest, str) else OnnxModelManifest.model_validate(raw_manifest)
            evidence = OnnxModelMetrics(
                accuracy=float(metrics["accuracy"]["metric_value"]), precision_at_k=float(metrics["precision_at_k"]["metric_value"]),
                expected_calibration_error=float(metrics["expected_calibration_error"]["metric_value"]),
                sample_count=int(metrics["accuracy"]["sample_count"]), evaluation_ref=str(metrics["accuracy"]["evaluation_ref"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelArtifactError("model artifact validation evidence is unavailable") from exc
        return StoredModelArtifact(row["id"], tenant, user, artifact_id, artifact_version, str(row["object_key"]), manifest, evidence, str(row["lifecycle_state"]))

    async def get_status(self, *, tenant_id: str, user_id: str, artifact_id: str, artifact_version: str) -> OnnxModelStatus:
        """Return redacted lifecycle state without reading model bytes or manifest JSON."""

        tenant, user = _scope_uuid(tenant_id), _scope_uuid(user_id)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """SELECT r.lifecycle_state, a.active, a.version AS assignment_version
                   FROM model_registry r LEFT JOIN model_assignments a
                     ON a.model_registry_id=r.id AND a.tenant_id=r.tenant_id AND a.user_id=r.user_id AND a.active=true
                   WHERE r.tenant_id=$1 AND r.user_id=$2 AND r.artifact_id=$3 AND r.artifact_version=$4""",
                tenant, user, artifact_id, artifact_version,
            )
        if row is None or str(row["lifecycle_state"]) not in _MODEL_STATES:
            raise ModelArtifactError("model artifact was not found")
        return OnnxModelStatus(
            artifact_id=artifact_id, artifact_version=artifact_version, lifecycle_state=str(row["lifecycle_state"]),
            active=bool(row["active"]), assignment_version=int(row["assignment_version"]) if row["assignment_version"] else None,
        )

    async def list_statuses(self, *, tenant_id: str, user_id: str) -> list[OnnxModelStatus]:
        """List redacted owner-scoped model lifecycle state without reading bytes."""

        tenant, user = _scope_uuid(tenant_id), _scope_uuid(user_id)
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT r.artifact_id, r.artifact_version, r.lifecycle_state,
                          COALESCE(a.active, false) AS active, a.version AS assignment_version
                   FROM model_registry r
                   LEFT JOIN model_assignments a
                     ON a.model_registry_id=r.id AND a.tenant_id=r.tenant_id
                     AND a.user_id=r.user_id AND a.active=true
                   WHERE r.tenant_id=$1 AND r.user_id=$2
                   ORDER BY r.updated_at DESC, r.artifact_id, r.artifact_version""",
                tenant,
                user,
            )
        return [
            OnnxModelStatus(
                artifact_id=str(row["artifact_id"]),
                artifact_version=str(row["artifact_version"]),
                lifecycle_state=str(row["lifecycle_state"]),
                active=bool(row["active"]),
                assignment_version=(
                    int(row["assignment_version"])
                    if row["assignment_version"] is not None
                    else None
                ),
            )
            for row in rows
        ]

    async def get_rollback_target(self, *, tenant_id: str, user_id: str) -> tuple[str, str, int]:
        """Resolve the active assignment's retained predecessor under one owner scope."""

        tenant, user = _scope_uuid(tenant_id), _scope_uuid(user_id)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """SELECT prior.artifact_id, prior.artifact_version, current.version
                   FROM model_assignments current JOIN model_registry prior ON prior.id=current.previous_model_id
                   WHERE current.tenant_id=$1 AND current.user_id=$2 AND current.active=true FOR UPDATE""",
                tenant, user,
            )
        if row is None:
            raise ModelArtifactError("no rollback model is available")
        return str(row["artifact_id"]), str(row["artifact_version"]), int(row["version"])

    async def activate(self, artifact: StoredModelArtifact, *, expected_version: int, correlation_id: UUID) -> OnnxModelStatus:
        """Atomically exchange one owner pointer after the caller's health inference passed."""

        if artifact.lifecycle_state not in {"registered", "rolled_back", "active"}:
            raise ModelArtifactError("only a registered model can be activated")
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                current = await conn.fetchrow(
                    """SELECT id,model_registry_id,version FROM model_assignments
                       WHERE tenant_id=$1 AND user_id=$2 AND active=true FOR UPDATE""",
                    artifact.tenant_id, artifact.user_id,
                )
                current_version = int(current["version"]) if current else 0
                if current_version != expected_version:
                    raise ModelArtifactConflictError("active model pointer changed; refresh and retry")
                if current and current["model_registry_id"] == artifact.registry_id:
                    return OnnxModelStatus(artifact_id=artifact.artifact_id, artifact_version=artifact.artifact_version,
                                           lifecycle_state="active", active=True, assignment_version=current_version)
                if current:
                    await conn.execute("UPDATE model_assignments SET active=false,updated_at=now(),version=version+1 WHERE id=$1", current["id"])
                    await conn.execute("UPDATE model_registry SET lifecycle_state='rolled_back',updated_at=now(),version=version+1 WHERE id=$1", current["model_registry_id"])
                row = await conn.fetchrow(
                    """INSERT INTO model_assignments(id,tenant_id,user_id,model_registry_id,assigned_at,active,previous_model_id,reason)
                       VALUES($1,$2,$3,$4,now(),true,$5,'owner_activation') RETURNING version""",
                    uuid4(), artifact.tenant_id, artifact.user_id, artifact.registry_id,
                    current["model_registry_id"] if current else None,
                )
                await conn.execute("UPDATE model_registry SET lifecycle_state='active',updated_at=now(),version=version+1 WHERE id=$1", artifact.registry_id)
                await self._audit(conn, artifact.tenant_id, artifact.user_id, artifact.registry_id, "model.activated", correlation_id, artifact.manifest.sha256)
        return OnnxModelStatus(artifact_id=artifact.artifact_id, artifact_version=artifact.artifact_version,
                               lifecycle_state="active", active=True, assignment_version=int(row["version"]))

    async def revoke(self, artifact: StoredModelArtifact, *, correlation_id: UUID) -> OnnxModelStatus:
        """Revoke future loading and clear its active pointer if one exists."""

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("UPDATE model_assignments SET active=false,updated_at=now(),version=version+1 WHERE tenant_id=$1 AND user_id=$2 AND model_registry_id=$3 AND active=true", artifact.tenant_id, artifact.user_id, artifact.registry_id)
                await conn.execute("UPDATE model_registry SET lifecycle_state='revoked',revoked_at=now(),updated_at=now(),version=version+1 WHERE id=$1 AND tenant_id=$2 AND user_id=$3", artifact.registry_id, artifact.tenant_id, artifact.user_id)
                await self._audit(conn, artifact.tenant_id, artifact.user_id, artifact.registry_id, "model.revoked", correlation_id, artifact.manifest.sha256)
        return OnnxModelStatus(artifact_id=artifact.artifact_id, artifact_version=artifact.artifact_version,
                               lifecycle_state="revoked", active=False)

    async def _audit(self, conn: Any, tenant: UUID, user: UUID, registry_id: UUID, event: str, correlation_id: UUID, artifact_hash: str) -> None:
        """Record only a hash and lifecycle event, never model or manifest contents."""

        await conn.execute(
            """INSERT INTO audit_log(id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id)
               VALUES($1,$2,$3,$4,'personalization_model',$5,'f134_t14',$6::jsonb,$7)""",
            uuid4(), tenant, user, event, str(registry_id), json.dumps({"artifact_hash": artifact_hash}), correlation_id,
        )
