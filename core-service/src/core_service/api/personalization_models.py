"""Owner-only ONNX upload, activation, and revocation routes for F134-T14."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import ValidationError

from contracts.api.v1.f134 import (
    OnnxModelManifest,
    OnnxModelMetrics,
    OnnxModelStatus,
    OnnxModelStatusPage,
)
from contracts.auth import Role
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.infrastructure.onnx_model_runtime import (
    ModelArtifactConflictError,
    ModelArtifactError,
    PrivateModelStorageError,
    get_personalization_model_service,
)
from core_service.middleware.errors import ApplicationError


router = APIRouter(prefix="/v1/personalization-models", tags=["personalization-models"])


def _owner_scope(ctx: RequestContext) -> tuple[str, str]:
    """Resolve scope from the authenticated owner, never from untrusted manifest fields."""

    if not ctx.principal:
        raise ApplicationError(code="unauthenticated", message="Authentication required", status_code=401)
    owner = next((scope for scope in ctx.principal.scopes if scope.role is Role.OWNER), None)
    if owner is None:
        raise ApplicationError(code="forbidden", message="Owner access is required", status_code=403)
    return owner.tenant_id, ctx.principal.user_id


def _correlation_id(ctx: RequestContext) -> UUID:
    """Convert the middleware correlation identifier into immutable audit context."""

    try:
        return UUID(str(ctx.correlation_id))
    except ValueError as exc:
        raise ApplicationError(code="invalid_request", message="Correlation ID is invalid", status_code=400) from exc


@router.get("", response_model=OnnxModelStatusPage)
async def list_personalization_models(
    ctx: RequestContext = Depends(get_request_context),
) -> OnnxModelStatusPage:
    """List only lifecycle metadata for the authenticated owner's model registry."""

    tenant_id, user_id = _owner_scope(ctx)
    return OnnxModelStatusPage(
        items=await get_personalization_model_service().list_statuses(
            tenant_id=tenant_id,
            user_id=user_id,
        )
    )


@router.post("", response_model=OnnxModelStatus, status_code=201)
async def upload_personalization_model(
    manifest: str = Form(...),
    metrics: str = Form(...),
    artifact: UploadFile = File(...),
    ctx: RequestContext = Depends(get_request_context),
) -> OnnxModelStatus:
    """Quarantine and validate a private ONNX upload for the authenticated owner."""

    tenant_id, user_id = _owner_scope(ctx)
    try:
        parsed_manifest = OnnxModelManifest.model_validate_json(manifest)
        parsed_metrics = OnnxModelMetrics.model_validate_json(metrics)
        payload = await artifact.read()
        return await get_personalization_model_service().upload(
            tenant_id=tenant_id, user_id=user_id, manifest=parsed_manifest, metrics=parsed_metrics,
            content_type=artifact.content_type or "", payload=payload, correlation_id=_correlation_id(ctx),
        )
    except ValidationError as exc:
        raise ApplicationError(code="validation_error", message="Model manifest is invalid", status_code=422) from exc
    except ModelArtifactError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc
    except PrivateModelStorageError as exc:
        raise ApplicationError(code="model_storage_unavailable", message="Private model storage is unavailable", status_code=503) from exc


@router.post("/{artifact_id}/{artifact_version}/activate", response_model=OnnxModelStatus)
async def activate_personalization_model(
    artifact_id: str,
    artifact_version: str,
    expected_previous_assignment_version: int,
    ctx: RequestContext = Depends(get_request_context),
) -> OnnxModelStatus:
    """Health-check and atomically make one validated private model active."""

    tenant_id, user_id = _owner_scope(ctx)
    try:
        return await get_personalization_model_service().activate(
            tenant_id=tenant_id, user_id=user_id, artifact_id=artifact_id, artifact_version=artifact_version,
            expected_version=expected_previous_assignment_version, correlation_id=_correlation_id(ctx),
        )
    except ModelArtifactConflictError as exc:
        raise ApplicationError(code="conflict", message=str(exc), status_code=409) from exc
    except ModelArtifactError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc
    except PrivateModelStorageError as exc:
        raise ApplicationError(code="model_storage_unavailable", message="Private model storage is unavailable", status_code=503) from exc


@router.post("/{artifact_id}/{artifact_version}/revoke", response_model=OnnxModelStatus)
async def revoke_personalization_model(
    artifact_id: str,
    artifact_version: str,
    ctx: RequestContext = Depends(get_request_context),
) -> OnnxModelStatus:
    """Revoke one owner-scoped artifact and force scoring callers to their fallback."""

    tenant_id, user_id = _owner_scope(ctx)
    try:
        return await get_personalization_model_service().revoke(
            tenant_id=tenant_id, user_id=user_id, artifact_id=artifact_id, artifact_version=artifact_version,
            correlation_id=_correlation_id(ctx),
        )
    except ModelArtifactError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc


@router.post("/rollback", response_model=OnnxModelStatus)
async def rollback_personalization_model(
    expected_previous_assignment_version: int,
    ctx: RequestContext = Depends(get_request_context),
) -> OnnxModelStatus:
    """Restore the retained predecessor through the same health-checked pointer exchange."""

    tenant_id, user_id = _owner_scope(ctx)
    try:
        return await get_personalization_model_service().rollback(
            tenant_id=tenant_id, user_id=user_id, expected_version=expected_previous_assignment_version,
            correlation_id=_correlation_id(ctx),
        )
    except ModelArtifactConflictError as exc:
        raise ApplicationError(code="conflict", message=str(exc), status_code=409) from exc
    except ModelArtifactError as exc:
        raise ApplicationError(code="validation_error", message=str(exc), status_code=422) from exc


@router.get("/{artifact_id}/{artifact_version}", response_model=OnnxModelStatus)
async def get_personalization_model_status(
    artifact_id: str,
    artifact_version: str,
    ctx: RequestContext = Depends(get_request_context),
) -> OnnxModelStatus:
    """Read only redacted state for one authenticated owner's artifact."""

    tenant_id, user_id = _owner_scope(ctx)
    try:
        return await get_personalization_model_service().status(
            tenant_id=tenant_id, user_id=user_id, artifact_id=artifact_id, artifact_version=artifact_version,
        )
    except ModelArtifactError as exc:
        raise ApplicationError(code="not_found", message="Model artifact was not found", status_code=404) from exc
