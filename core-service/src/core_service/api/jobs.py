"""Endpoint status dan retry pekerjaan asinkron."""

from fastapi import APIRouter, Depends, Path
from contracts.api.v1.jobs import Job
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from .dependencies import get_request_context, require_active_tenant
from ..domain.job_repository import get_job_repo
from ..middleware.errors import ApplicationError

router = APIRouter(prefix="/v1", tags=["jobs"])

@router.get("/jobs/{job_id}", response_model=Job)
def get_job_status(
    job_id: str = Path(...),
    ctx: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """
    Get the status of an async job.
    This endpoint is used for polling async operations (e.g. export, report generation).
    Tenant scoping ensures users can only read jobs created within their tenant.
    """
    tenant_id = scope.tenant_id
    repo = get_job_repo()
    job = repo.get_job(tenant_id=tenant_id, job_id=job_id)
    
    if not job:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message="Job not found", status_code=404)
        
    return job
