"""Durable paper and daily-list read routes enabled by F134-T04 production composition."""

from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Path, Query

from contracts.api.v1 import DailyList, Paper, PaperPage
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.domain.paper_repository import get_paper_read_repo
from core_service.middleware.errors import ApplicationError


router = APIRouter(prefix="/v1", tags=["papers"])


def _tenant_id(ctx: RequestContext) -> str:
    if not ctx.principal:
        raise ApplicationError(code="unauthorized", message="Authentication required", status_code=401)
    if not ctx.principal.scopes:
        raise ApplicationError(code="forbidden", message="No active tenant scope", status_code=403)
    return ctx.principal.scopes[0].tenant_id


@router.get("/papers", response_model=PaperPage)
async def list_papers(
    cursor: Optional[str] = Query(None),
    page_size: int = Query(25, ge=1, le=100),
    status: Literal["deferred", "rejected", "processing", "report_ready"] | None = Query(None),
    ctx: RequestContext = Depends(get_request_context),
):
    """List canonical papers for the active tenant/user scope."""
    tenant_id = _tenant_id(ctx)
    repo = get_paper_read_repo()
    if status == "deferred":
        return await repo.get_pending_papers(tenant_id, ctx.principal.user_id, cursor, page_size)
    if status == "rejected":
        return await repo.get_recent_rejected_papers(tenant_id, ctx.principal.user_id, cursor, page_size)
    if status in ("processing", "report_ready"):
        return await repo.list_papers_by_status(tenant_id, ctx.principal.user_id, status, cursor, page_size)
    return await repo.list_papers(tenant_id, ctx.principal.user_id, cursor, page_size)


@router.get("/papers/{paper_id}", response_model=Paper)
async def get_paper(
    paper_id: str = Path(...), ctx: RequestContext = Depends(get_request_context)
):
    """Return a paper only when it belongs to the active tenant/user scope."""
    paper = await get_paper_read_repo().get_paper(
        _tenant_id(ctx), ctx.principal.user_id, paper_id
    )
    if paper is None:
        raise ApplicationError(code="not_found", message="Paper not found", status_code=404)
    return paper


@router.get("/daily-lists/{local_date}", response_model=DailyList)
async def get_daily_list(
    local_date: date = Path(...), ctx: RequestContext = Depends(get_request_context)
):
    """Return a daily list only when it belongs to the active tenant/user scope."""
    daily_list = await get_paper_read_repo().get_daily_list(
        _tenant_id(ctx), ctx.principal.user_id, local_date
    )
    if daily_list is None:
        raise ApplicationError(code="not_found", message="Daily list not found", status_code=404)
    return daily_list
