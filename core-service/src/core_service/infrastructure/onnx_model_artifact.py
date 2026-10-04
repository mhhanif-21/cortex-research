"""Validated ONNX artifact intake primitives and private Storage adapter.

The Core owns authenticated HTTP ingress and delegates no model payload to logs.
It accepts only ONNX protobuf bytes plus the versioned shared manifest and stores
the payload in private Supabase Storage.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from typing import Any
from uuid import UUID

import httpx
import numpy as np
import onnx
import onnxruntime as ort

from contracts.api.v1.onnx_models import OnnxModelManifest, OnnxModelMetrics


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


def _last_dimension(shape: list[Any]) -> int | None:
    """Return only a concrete final tensor dimension; dynamic feature width is forbidden."""

    if not shape:
        return None
    value = shape[-1]
    return value if isinstance(value, int) and value > 0 else None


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
