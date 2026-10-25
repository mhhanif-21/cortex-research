"""Rute mutasi paper lama yang sengaja dikecualikan dari produksi."""

import json
from typing import Any
from fastapi import APIRouter, Depends, Header, Path

from contracts.api.v1 import TriageRequest, TriageResult
from contracts.api.v1.papers import AuditEntry, TriageUndoRequest
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from core_service.api.dependencies import get_request_context, require_active_tenant
from core_service.domain.triage_service import get_triage_service
from core_service.infrastructure.triage_runtime import TriageConflictError, TriageNotFoundError, TriageUndoError
from core_service.middleware.errors import ApplicationError


router = APIRouter(prefix="/v1", tags=["papers"])


@router.post("/papers/{paper_id}/triage", response_model=TriageResult)
async def triage_paper(
    request: TriageRequest,
    paper_id: str = Path(...),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    x_correlation_id: str = Header(..., alias="X-Correlation-ID"),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Apply a triage decision through the legacy capability during local/test runs."""
    tenant_id = scope.tenant_id
    try:
        return await get_triage_service().triage_paper(tenant_id=tenant_id, user_id=ctx.principal.user_id, paper_id=paper_id, request=request, idempotency_key=idempotency_key)
    except TriageNotFoundError as exc:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message="Paper not found", status_code=404) from exc
    except TriageConflictError as exc:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(exc), status_code=409) from exc
    except ValueError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc


@router.post("/papers/{paper_id}/triage/undo", status_code=204)
async def undo_triage_paper(
    request: TriageUndoRequest,
    paper_id: str,
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Undo a signed decision only within its bounded server-side window."""
    try:
        await get_triage_service().undo_triage(scope.tenant_id, ctx.principal.user_id, paper_id, request.undo_token)
    except TriageUndoError as exc:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(exc), status_code=409) from exc
    except TriageConflictError as exc:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(exc), status_code=409) from exc


@router.get("/audit/triage", response_model=list[AuditEntry])
async def list_triage_audit(
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Return the active caller's redacted, retained 30-day triage audit events."""
    repository = getattr(get_triage_service(), "_repository", None)
    if repository is None:
        raise ApplicationError(code=ErrorCode.UNAVAILABLE, message="Triage audit is not configured", status_code=503)
    rows = await repository.list_audit(tenant_id=scope.tenant_id, user_id=ctx.principal.user_id)
    def _safe_metadata(val: Any) -> dict[str, Any]:
        """Mengurai metadata audit menjadi objek JSON dan mengabaikan bentuk yang tidak didukung."""
        if isinstance(val, dict):
            return val
        if isinstance(val, str):
            try:
                parsed = json.loads(val)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
        return {}

    return [
        AuditEntry(
            id=str(row["id"]),
            event_type=str(row["event_type"]),
            entity_type=row["entity_type"],
            entity_id=row["entity_id"],
            reason=row["reason"],
            metadata=_safe_metadata(row["metadata"]),
            created_at=row["created_at"],
        )
        for row in rows
    ]
