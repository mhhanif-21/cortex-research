"""Validated ONNX artifact intake and durable per-owner activation for F134-T14.

The Core owns authenticated HTTP ingress and delegates no model payload to logs.
It accepts only ONNX protobuf bytes plus the versioned shared manifest, stores the
payload in private Supabase Storage, and updates PostgreSQL state transactionally.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from typing import Any
from uuid import UUID, uuid4

import httpx
import numpy as np
import onnx
import onnxruntime as ort

from contracts.api.v1.f134 import OnnxModelManifest, OnnxModelMetrics, OnnxModelStatus


MAX_MODEL_BYTES = 256 * 1024 * 1024
_ALLOWED_OPERATORS = frozenset({
    "Add", "BatchNormalization", "Cast", "Clip", "Concat", "Div", "Flatten", "Gemm",
    "Identity", "MatMul", "Mul", "ReduceMean", "Relu", "Reshape", "Sigmoid", "Sub", "Tanh",
})
_MODEL_STATES = {"quarantined", "validated", "registered", "active", "rolled_back", "revoked", "rejected"}


class ModelArtifactError(ValueError):
    """Raised for a redacted model intake or lifecycle rejection."""


class ModelArtifactConflictError(ModelArtifactError):
    """Raised when an activation compares against an outdated active pointer."""


class PrivateModelStorageError(RuntimeError):
    """Raised when private Supabase Storage cannot safely complete an operation."""


@dataclass(frozen=True)
class StoredModelArtifact:
    """Persisted immutable artifact metadata; never exposes artifact bytes."""

    registry_id: UUID
    tenant_id: UUID
    user_id: UUID
    artifact_id: str
    artifact_version: str
    object_key: str
    manifest: OnnxModelManifest
    metrics: OnnxModelMetrics
    lifecycle_state: str


def _uuid(value: str) -> UUID:
    try:
        return UUID(value)
    except (TypeError, ValueError) as exc:
        raise ModelArtifactError("tenant and user identifiers must be UUIDs") from exc


def _sha256(payload: bytes) -> str:
    return "sha256:" + sha256(payload).hexdigest()


def _manifest_hash(manifest: OnnxModelManifest, metrics: OnnxModelMetrics) -> str:
    """Hash canonical metadata for audit without retaining a second mutable payload."""

    payload = {"manifest": manifest.model_dump(mode="json"), "metrics": metrics.model_dump(mode="json")}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return _sha256(encoded)


def private_model_object_key(*, tenant_id: UUID, user_id: UUID, artifact_hash: str) -> str:
    """Create an immutable tenant/user Storage key from the verified content hash."""

    return f"tenants/{tenant_id}/users/{user_id}/models/{artifact_hash.removeprefix('sha256:')}.onnx"


class OnnxRuntimeValidator:
    """Validate one standard ONNX graph and perform a zero-input health inference.

    No custom execution provider or custom-op library is loaded. Unsupported or
    custom graph operators fail when parsed by ``onnx``/ONNX Runtime.
    """

    def validate(self, payload: bytes, manifest: OnnxModelManifest) -> None:
        """Reject hash, protobuf, operator, contract, or runtime incompatibilities."""

        if not 0 < len(payload) <= MAX_MODEL_BYTES:
            raise ModelArtifactError("artifact size is outside the allowed bound")
        if not payload.startswith(b"\x08"):
            raise ModelArtifactError("artifact magic bytes are not an ONNX model")
        if _sha256(payload) != manifest.sha256:
            raise ModelArtifactError("artifact hash does not match the manifest")
        try:
            model = onnx.load_model_from_string(payload)
            onnx.checker.check_model(model)
        except Exception as exc:
            raise ModelArtifactError("artifact graph is invalid") from exc
        imports = [(item.domain, item.version) for item in model.opset_import]
        if imports != [("", manifest.onnx_opset)]:
            raise ModelArtifactError("artifact opset does not match the manifest")
        if any(node.domain or node.op_type not in _ALLOWED_OPERATORS for node in model.graph.node):
            raise ModelArtifactError("artifact contains a disallowed operator")
        try:
            session = ort.InferenceSession(payload, providers=["CPUExecutionProvider"])
        except Exception as exc:
            raise ModelArtifactError("artifact is incompatible with ONNX Runtime") from exc
        inputs, outputs = session.get_inputs(), session.get_outputs()
        if len(inputs) != 1 or len(outputs) != 1:
            raise ModelArtifactError("artifact must have exactly one input and one output")
        input_meta, output_meta = inputs[0], outputs[0]
        if input_meta.type != "tensor(float)" or output_meta.type != "tensor(float)":
            raise ModelArtifactError("artifact input and output must be float tensors")
        if _last_dimension(input_meta.shape) != manifest.input_dimension:
            raise ModelArtifactError("artifact input shape does not match the manifest")
        if _last_dimension(output_meta.shape) != manifest.output_dimension:
            raise ModelArtifactError("artifact output shape does not match the manifest")
        try:
            result = session.run(None, {input_meta.name: np.zeros((1, manifest.input_dimension), dtype=np.float32)})
        except Exception as exc:
            raise ModelArtifactError("artifact health inference failed") from exc
        if len(result) != 1 or np.asarray(result[0]).shape[-1] != manifest.output_dimension:
            raise ModelArtifactError("artifact health inference output is invalid")


def _last_dimension(shape: list[Any]) -> int | None:
    """Return only a concrete final tensor dimension; dynamic feature width is forbidden."""

    if not shape:
        return None
    value = shape[-1]
    return value if isinstance(value, int) and value > 0 else None


class SupabasePrivateModelStorage:
    """Production adapter for immutable private ONNX object storage."""

    def __init__(self, *, base_url: str, service_key: str, bucket: str = "private-personalization-models") -> None:
        if not base_url.startswith("https://") or not service_key.strip() or not bucket:
            raise PrivateModelStorageError("private model Storage configuration is invalid")
        self._base_url, self._service_key, self._bucket = base_url.rstrip("/"), service_key, bucket

    @classmethod
    def from_environment(cls) -> "SupabasePrivateModelStorage":
        """Load only non-public Storage configuration and fail closed when missing."""

        return cls(
            base_url=os.getenv("SUPABASE_URL", "").strip(),
            service_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
            bucket=os.getenv("SUPABASE_PERSONALIZATION_MODEL_BUCKET", "private-personalization-models").strip(),
        )

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._service_key}", "apikey": self._service_key}

    async def put(self, object_key: str, payload: bytes) -> None:
        """Write immutable ONNX bytes; a duplicate key is idempotent, never overwritten."""

        headers = {**self._headers(), "Content-Type": "application/onnx", "x-upsert": "false"}
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{self._base_url}/storage/v1/object/{self._bucket}/{object_key}", headers=headers, content=payload,
            )
        if response.status_code not in {200, 201, 409}:
            raise PrivateModelStorageError("private model upload did not succeed")

    async def get(self, object_key: str) -> bytes:
        """Read one private object for validation only; callers must not log its contents."""

        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(
                f"{self._base_url}/storage/v1/object/{self._bucket}/{object_key}", headers=self._headers(),
            )
        if response.status_code != 200 or not response.content:
            raise PrivateModelStorageError("private model artifact is unavailable")
        return response.content


class AsyncpgModelArtifactRepository:
    """Durable registry, audit, and atomic active-pointer adapter scoped per owner."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def create_quarantined(
        self, *, tenant_id: str, user_id: str, manifest: OnnxModelManifest, metrics: OnnxModelMetrics,
        object_key: str, byte_size: int, correlation_id: UUID,
    ) -> StoredModelArtifact:
        """Persist immutable quarantine metadata before graph validation can promote it."""

        tenant, user = _uuid(tenant_id), _uuid(user_id)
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

        tenant, user = _uuid(tenant_id), _uuid(user_id)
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

        tenant, user = _uuid(tenant_id), _uuid(user_id)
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

        tenant, user = _uuid(tenant_id), _uuid(user_id)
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

        tenant, user = _uuid(tenant_id), _uuid(user_id)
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


class PersonalizationModelService:
    """Coordinate private storage and PostgreSQL without using a test-only runtime adapter."""

    def __init__(self, repository: AsyncpgModelArtifactRepository, storage: SupabasePrivateModelStorage, validator: OnnxRuntimeValidator | None = None) -> None:
        self._repository, self._storage, self._validator = repository, storage, validator or OnnxRuntimeValidator()

    async def upload(self, *, tenant_id: str, user_id: str, manifest: OnnxModelManifest, metrics: OnnxModelMetrics, content_type: str, payload: bytes, correlation_id: UUID) -> OnnxModelStatus:
        """Upload to quarantine, validate with the real runtime, and retain rejection evidence."""

        if content_type.split(";", 1)[0].strip().lower() != "application/onnx":
            raise ModelArtifactError("model content type must be application/onnx")
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        if (manifest.tenant_id, manifest.user_id) != (tenant, user):
            raise ModelArtifactError("manifest scope does not match the authenticated owner")
        if len(payload) > MAX_MODEL_BYTES or _sha256(payload) != manifest.sha256 or not payload.startswith(b"\x08"):
            raise ModelArtifactError("model upload failed integrity validation")
        object_key = private_model_object_key(tenant_id=tenant, user_id=user, artifact_hash=manifest.sha256)
        await self._storage.put(object_key, payload)
        artifact = await self._repository.create_quarantined(tenant_id=tenant_id, user_id=user_id, manifest=manifest, metrics=metrics, object_key=object_key, byte_size=len(payload), correlation_id=correlation_id)
        if artifact.lifecycle_state == "registered":
            return OnnxModelStatus(artifact_id=artifact.artifact_id, artifact_version=artifact.artifact_version, lifecycle_state="registered", active=False)
        try:
            self._validator.validate(payload, manifest)
        except ModelArtifactError:
            await self._repository.mark_validation(artifact, valid=False, correlation_id=correlation_id)
            raise
        validated = await self._repository.mark_validation(artifact, valid=True, correlation_id=correlation_id)
        return OnnxModelStatus(artifact_id=validated.artifact_id, artifact_version=validated.artifact_version, lifecycle_state="registered", active=False)

    async def activate(self, *, tenant_id: str, user_id: str, artifact_id: str, artifact_version: str, expected_version: int, correlation_id: UUID) -> OnnxModelStatus:
        """Health-check a private candidate before atomically switching its pointer."""

        artifact = await self._repository.get_artifact(tenant_id=tenant_id, user_id=user_id, artifact_id=artifact_id, artifact_version=artifact_version)
        self._validator.validate(await self._storage.get(artifact.object_key), artifact.manifest)
        return await self._repository.activate(artifact, expected_version=expected_version, correlation_id=correlation_id)

    async def rollback(self, *, tenant_id: str, user_id: str, expected_version: int, correlation_id: UUID) -> OnnxModelStatus:
        """Restore the retained previous model only after its private health inference passes."""

        artifact_id, artifact_version, actual_version = await self._repository.get_rollback_target(tenant_id=tenant_id, user_id=user_id)
        if actual_version != expected_version:
            raise ModelArtifactConflictError("active model pointer changed; refresh and retry")
        return await self.activate(
            tenant_id=tenant_id, user_id=user_id, artifact_id=artifact_id, artifact_version=artifact_version,
            expected_version=expected_version, correlation_id=correlation_id,
        )

    async def revoke(self, *, tenant_id: str, user_id: str, artifact_id: str, artifact_version: str, correlation_id: UUID) -> OnnxModelStatus:
        """Revoke only the authenticated owner's candidate and active reference if applicable."""

        artifact = await self._repository.get_artifact(tenant_id=tenant_id, user_id=user_id, artifact_id=artifact_id, artifact_version=artifact_version)
        return await self._repository.revoke(artifact, correlation_id=correlation_id)

    async def status(self, *, tenant_id: str, user_id: str, artifact_id: str, artifact_version: str) -> OnnxModelStatus:
        """Expose only lifecycle/pointer metadata for a model owned by the caller."""

        return await self._repository.get_status(tenant_id=tenant_id, user_id=user_id, artifact_id=artifact_id, artifact_version=artifact_version)

    async def list_statuses(self, *, tenant_id: str, user_id: str) -> list[OnnxModelStatus]:
        """Expose all redacted model states required by the owner settings screen."""

        return await self._repository.list_statuses(tenant_id=tenant_id, user_id=user_id)


_model_service: PersonalizationModelService | None = None


def set_personalization_model_service(service: PersonalizationModelService | None) -> None:
    """Set the production service during Core composition or an isolated API test."""

    global _model_service
    _model_service = service


def get_personalization_model_service() -> PersonalizationModelService:
    """Fail closed instead of falling back to a memory registry."""

    if _model_service is None:
        raise RuntimeError("PersonalizationModelService not configured")
    return _model_service


__all__ = [
    "AsyncpgModelArtifactRepository", "ModelArtifactConflictError", "ModelArtifactError", "OnnxRuntimeValidator",
    "PersonalizationModelService", "PrivateModelStorageError", "StoredModelArtifact", "SupabasePrivateModelStorage",
    "get_personalization_model_service", "private_model_object_key", "set_personalization_model_service",
]
