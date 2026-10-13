"""Route owner untuk unggah, aktivasi, dan pencabutan model ONNX privat."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import ValidationError

from contracts.api.v1.onnx_models import (
    OnnxModelManifest,
    OnnxModelMetrics,
    OnnxModelStatus,
    OnnxModelStatusPage,
)
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from core_service.api.dependencies import get_request_context, require_owner_tenant
from core_service.infrastructure.onnx_model_runtime import (
    ModelArtifactConflictError,
    ModelArtifactError,
    PrivateModelStorageError,
    get_personalization_model_service,
)
from core_service.middleware.errors import ApplicationError


router = APIRouter(prefix="/v1/personalization-models", tags=["personalization-models"])


def _correlation_id(ctx: RequestContext) -> UUID:
    """Mengubah correlation id middleware menjadi UUID audit yang immutable."""

    try:
        return UUID(str(ctx.correlation_id))
    except ValueError as exc:
        raise ApplicationError(code=ErrorCode.BAD_REQUEST, message="Correlation ID is invalid", status_code=400) from exc


@router.get("", response_model=OnnxModelStatusPage)
async def list_personalization_models(
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_owner_tenant),
) -> OnnxModelStatusPage:
    """Menampilkan hanya metadata lifecycle registry model milik owner tenant aktif."""

    return OnnxModelStatusPage(
        items=await get_personalization_model_service().list_statuses(
            tenant_id=scope.tenant_id,
            user_id=ctx.principal.user_id,
        )
    )


@router.post("", response_model=OnnxModelStatus, status_code=201)
async def upload_personalization_model(
    manifest: str = Form(...),
    metrics: str = Form(...),
    artifact: UploadFile = File(...),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_owner_tenant),
) -> OnnxModelStatus:
    """Mengarantina dan memvalidasi unggahan ONNX privat milik owner terautentikasi."""

    try:
        parsed_manifest = OnnxModelManifest.model_validate_json(manifest)
        parsed_metrics = OnnxModelMetrics.model_validate_json(metrics)
        payload = await artifact.read()
        return await get_personalization_model_service().upload(
            tenant_id=scope.tenant_id, user_id=ctx.principal.user_id, manifest=parsed_manifest, metrics=parsed_metrics,
            content_type=artifact.content_type or "", payload=payload, correlation_id=_correlation_id(ctx),
        )
    except ValidationError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message="Model manifest is invalid", status_code=422) from exc
    except ModelArtifactError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc
    except PrivateModelStorageError as exc:
        raise ApplicationError(code=ErrorCode.MODEL_STORAGE_UNAVAILABLE, message="Private model storage is unavailable", status_code=503) from exc


@router.post("/{artifact_id}/{artifact_version}/activate", response_model=OnnxModelStatus)
async def activate_personalization_model(
    artifact_id: str,
    artifact_version: str,
    expected_previous_assignment_version: int,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_owner_tenant),
) -> OnnxModelStatus:
    """Health-check lalu mengaktifkan satu model privat owner secara atomik."""

    try:
        return await get_personalization_model_service().activate(
            tenant_id=scope.tenant_id, user_id=ctx.principal.user_id, artifact_id=artifact_id, artifact_version=artifact_version,
            expected_version=expected_previous_assignment_version, correlation_id=_correlation_id(ctx),
        )
    except ModelArtifactConflictError as exc:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(exc), status_code=409) from exc
    except ModelArtifactError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc
    except PrivateModelStorageError as exc:
        raise ApplicationError(code=ErrorCode.MODEL_STORAGE_UNAVAILABLE, message="Private model storage is unavailable", status_code=503) from exc


@router.post("/{artifact_id}/{artifact_version}/revoke", response_model=OnnxModelStatus)
async def revoke_personalization_model(
    artifact_id: str,
    artifact_version: str,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_owner_tenant),
) -> OnnxModelStatus:
    """Mencabut satu artefak milik owner dan memaksa pemanggil skoring ke fallback."""

    try:
        return await get_personalization_model_service().revoke(
            tenant_id=scope.tenant_id, user_id=ctx.principal.user_id, artifact_id=artifact_id, artifact_version=artifact_version,
            correlation_id=_correlation_id(ctx),
        )
    except ModelArtifactError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc


@router.post("/rollback", response_model=OnnxModelStatus)
async def rollback_personalization_model(
    expected_previous_assignment_version: int,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_owner_tenant),
) -> OnnxModelStatus:
    """Memulihkan model pendahulu melalui pertukaran pointer dengan health check."""

    try:
        return await get_personalization_model_service().rollback(
            tenant_id=scope.tenant_id, user_id=ctx.principal.user_id, expected_version=expected_previous_assignment_version,
            correlation_id=_correlation_id(ctx),
        )
    except ModelArtifactConflictError as exc:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(exc), status_code=409) from exc
    except ModelArtifactError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc


@router.get("/{artifact_id}/{artifact_version}", response_model=OnnxModelStatus)
async def get_personalization_model_status(
    artifact_id: str,
    artifact_version: str,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_owner_tenant),
) -> OnnxModelStatus:
    """Membaca hanya state teredaksi milik owner untuk satu artefak."""

    try:
        return await get_personalization_model_service().status(
            tenant_id=scope.tenant_id, user_id=ctx.principal.user_id, artifact_id=artifact_id, artifact_version=artifact_version,
        )
    except ModelArtifactError as exc:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message="Model artifact was not found", status_code=404) from exc
