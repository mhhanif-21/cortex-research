from fastapi import APIRouter, Depends, Header
from contracts.api.v1.sync import SyncBatch, SyncBatchResult
from contracts.context import RequestContext
from .dependencies import get_request_context
from ..domain.sync_resolver import get_sync_resolver
from ..middleware.errors import ApplicationError

router = APIRouter(prefix="/v1", tags=["sync"])

def get_tenant_id(ctx: RequestContext) -> str:
    if not ctx.principal:
        raise ApplicationError(code="unauthorized", message="Authentication required", status_code=401)
    if not ctx.principal.scopes:
        raise ApplicationError(code="forbidden", message="No active tenant scope", status_code=403)
    return ctx.principal.scopes[0].tenant_id

@router.post("/sync/mutations", response_model=SyncBatchResult)
def apply_sync_mutations(
    batch: SyncBatch,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    x_correlation_id: str = Header(..., alias="X-Correlation-ID"),
    ctx: RequestContext = Depends(get_request_context)
):
    """
    Apply a batch of mutations (skeleton).
    Actual offline conflict resolution is handled in Sprint 7.
    """
    tenant_id = get_tenant_id(ctx)
    user_id = ctx.principal.user_id
    resolver = get_sync_resolver()
    return resolver.apply_batch(tenant_id, user_id, batch)
