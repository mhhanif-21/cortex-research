"""Mengoordinasikan penyimpanan ONNX privat, registry PostgreSQL, dan aktivasi siklus hidup."""

from __future__ import annotations

import asyncio
from uuid import UUID

from contracts.api.v1.onnx_models import OnnxModelManifest, OnnxModelMetrics, OnnxModelStatus
from core_service.infrastructure.onnx_model_artifact import (
    MAX_MODEL_BYTES,
    _scope_uuid,
    _sha256,
    ModelArtifactConflictError,
    ModelArtifactError,
    OnnxRuntimeValidator,
    PrivateModelStorageError,
    StoredModelArtifact,
    SupabasePrivateModelStorage,
    private_model_object_key,
)
from core_service.infrastructure.onnx_model_registry import AsyncpgModelArtifactRepository
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding


class PersonalizationModelService:
    """Coordinate private storage and PostgreSQL without using a test-only runtime adapter."""

    def __init__(self, repository: AsyncpgModelArtifactRepository, storage: SupabasePrivateModelStorage, validator: OnnxRuntimeValidator | None = None) -> None:
        """Mengikat repository, storage, validator untuk operasi PersonalizationModelService."""
        self._repository, self._storage, self._validator = repository, storage, validator or OnnxRuntimeValidator()

    async def upload(self, *, tenant_id: str, user_id: str, manifest: OnnxModelManifest, metrics: OnnxModelMetrics, content_type: str, payload: bytes, correlation_id: UUID) -> OnnxModelStatus:
        """Upload to quarantine, validate with the real runtime, and retain rejection evidence."""

        if content_type.split(";", 1)[0].strip().lower() != "application/onnx":
            raise ModelArtifactError("model content type must be application/onnx")
        tenant, user = _scope_uuid(tenant_id), _scope_uuid(user_id)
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
            # Inferensi ONNX Runtime bersifat CPU-bound; jalankan di thread agar event loop HTTP tetap bebas.
            await asyncio.to_thread(self._validator.validate, payload, manifest)
        except ModelArtifactError:
            await self._repository.mark_validation(artifact, valid=False, correlation_id=correlation_id)
            raise
        validated = await self._repository.mark_validation(artifact, valid=True, correlation_id=correlation_id)
        return OnnxModelStatus(artifact_id=validated.artifact_id, artifact_version=validated.artifact_version, lifecycle_state="registered", active=False)

    async def activate(self, *, tenant_id: str, user_id: str, artifact_id: str, artifact_version: str, expected_version: int, correlation_id: UUID) -> OnnxModelStatus:
        """Health-check a private candidate before atomically switching its pointer."""

        artifact = await self._repository.get_artifact(tenant_id=tenant_id, user_id=user_id, artifact_id=artifact_id, artifact_version=artifact_version)
        payload = await self._storage.get(artifact.object_key)
        # Health-check memuat sesi ONNX Runtime; pindahkan ke thread agar tidak memblokir event loop.
        await asyncio.to_thread(self._validator.validate, payload, artifact.manifest)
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
    if set_runtime_binding("personalization_model_service", service):
        return
    _model_service = service


def get_personalization_model_service() -> PersonalizationModelService:
    """Fail closed instead of falling back to a memory registry."""

    service = get_runtime_binding("personalization_model_service", _model_service)
    if service is None:
        raise RuntimeError("PersonalizationModelService not configured")
    return service


__all__ = [
    "AsyncpgModelArtifactRepository", "ModelArtifactConflictError", "ModelArtifactError", "OnnxRuntimeValidator",
    "PersonalizationModelService", "PrivateModelStorageError", "StoredModelArtifact", "SupabasePrivateModelStorage",
    "get_personalization_model_service", "private_model_object_key", "set_personalization_model_service",
]
