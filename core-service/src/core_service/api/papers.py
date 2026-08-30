from fastapi import APIRouter, Depends, Query, Path, Header
from typing import Optional
from datetime import date
from contracts.api.v1 import Paper, PaperPage, DailyList, TriageRequest, TriageResult
from contracts.context import RequestContext
from .dependencies import get_request_context
from ..domain.paper_repository import get_paper_repo
from ..domain.triage_service import get_triage_service
from ..middleware.errors import ApplicationError

router = APIRouter(prefix="/v1", tags=["papers"])

def get_tenant_id(ctx: RequestContext) -> str:
    if not ctx.principal:
        raise ApplicationError(code="unauthorized", message="Authentication required", status_code=401)
    if not ctx.principal.scopes:
        raise ApplicationError(code="forbidden", message="No active tenant scope", status_code=403)
    return ctx.principal.scopes[0].tenant_id

@router.get("/papers", response_model=PaperPage)
def list_papers(
    cursor: Optional[str] = Query(None),
    page_size: int = Query(25, ge=1, le=100),
    ctx: RequestContext = Depends(get_request_context)
):
    """
    List papers for the active tenant.
    Note: Paper ingestion is handled asynchronously via the worker service
    and is out of scope for these read-only shell APIs.
    """
    tenant_id = get_tenant_id(ctx)
    repo = get_paper_repo()
    return repo.list_papers(tenant_id, cursor, page_size)

@router.get("/papers/{paper_id}", response_model=Paper)
def get_paper(
    paper_id: str = Path(...),
    ctx: RequestContext = Depends(get_request_context)
):
    tenant_id = get_tenant_id(ctx)
    repo = get_paper_repo()
    paper = repo.get_paper(tenant_id, paper_id)
    if not paper:
        raise ApplicationError(code="not_found", message="Paper not found", status_code=404)
    return paper

@router.get("/daily-lists/{local_date}", response_model=DailyList)
def get_daily_list(
    local_date: date = Path(...),
    ctx: RequestContext = Depends(get_request_context)
):
    tenant_id = get_tenant_id(ctx)
    repo = get_paper_repo()
    daily_list = repo.get_daily_list(tenant_id, local_date)
    if not daily_list:
        raise ApplicationError(code="not_found", message="Daily list not found", status_code=404)
    return daily_list

@router.post("/papers/{paper_id}/triage", response_model=TriageResult)
async def triage_paper(
    request: TriageRequest,
    paper_id: str = Path(...),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    x_correlation_id: str = Header(..., alias="X-Correlation-ID"),
    ctx: RequestContext = Depends(get_request_context)
):
    """
    Apply a triage decision to a paper.
    Validations for idempotency and correlation headers are enforced.
    Actual paper state transitions will be implemented in the domain service in Sprint 4.
    """
    tenant_id = get_tenant_id(ctx)
    user_id = ctx.principal.user_id
    service = get_triage_service()
    
    # We pass idempotency_key explicitly or rely on ctx.idempotency_key
    # since we validated it via Header(...)
    return await service.triage_paper(
        tenant_id=tenant_id,
        user_id=user_id,
        paper_id=paper_id,
        request=request,
        idempotency_key=idempotency_key
    )
