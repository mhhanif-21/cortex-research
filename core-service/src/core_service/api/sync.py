"""Endpoint sinkronisasi batch mutasi klien."""

from fastapi import APIRouter, Depends, Header
from contracts.api.v1.sync import SyncBatch, SyncBatchResult
from contracts.auth import TenantScope
from contracts.context import RequestContext
from .dependencies import get_request_context, require_active_tenant
from ..domain.sync_resolver import get_sync_resolver

router = APIRouter(prefix="/v1", tags=["sync"])

@router.post("/sync/mutations", response_model=SyncBatchResult)
def apply_sync_mutations(
    batch: SyncBatch,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    x_correlation_id: str = Header(..., alias="X-Correlation-ID"),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """
    Apply a batch of mutations (skeleton).
    Actual offline conflict resolution is handled in Sprint 7.
    """
    tenant_id = scope.tenant_id
    user_id = ctx.principal.user_id
    resolver = get_sync_resolver()
    return resolver.apply_batch(tenant_id, user_id, batch)
