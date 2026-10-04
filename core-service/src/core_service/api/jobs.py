from fastapi import APIRouter, Depends, Path
from contracts.api.v1.jobs import Job
from contracts.context import RequestContext
from .dependencies import get_request_context
from ..domain.job_repository import get_job_repo
from ..middleware.errors import ApplicationError

router = APIRouter(prefix="/v1", tags=["jobs"])

def get_tenant_id(ctx: RequestContext) -> str:
    if not ctx.principal:
        raise ApplicationError(code="unauthorized", message="Authentication required", status_code=401)
    if not ctx.principal.scopes:
        raise ApplicationError(code="forbidden", message="No active tenant scope", status_code=403)
    return ctx.principal.scopes[0].tenant_id

@router.get("/jobs/{job_id}", response_model=Job)
def get_job_status(
    job_id: str = Path(...),
    ctx: RequestContext = Depends(get_request_context)
):
    """
    Get the status of an async job.
    This endpoint is used for polling async operations (e.g. export, report generation).
    Tenant scoping ensures users can only read jobs created within their tenant.
    """
    tenant_id = get_tenant_id(ctx)
    repo = get_job_repo()
    job = repo.get_job(tenant_id=tenant_id, job_id=job_id)
    
    if not job:
        raise ApplicationError(code="not_found", message="Job not found", status_code=404)
        
    return job
