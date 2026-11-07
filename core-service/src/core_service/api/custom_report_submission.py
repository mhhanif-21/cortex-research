"""Pengakuan command laporan custom bersama untuk endpoint baru dan endpoint generate existing."""

from contracts.api.v1.report_pipeline import ReportGenerationSubmission
from contracts.errors import ErrorCode
from core_service.domain.report_pipeline_helpers import public_job_status
from core_service.middleware.errors import ApplicationError
from persistence.custom_reports import CustomReportRepository
from persistence.format_studio import StudioConflictError, StudioNotFoundError


async def submit_custom_report(repo, request, correlation_id, *, idempotency_key=None):
    """Menggunakan satu admission dan response contract untuk seluruh pengajuan custom eksplisit."""
    repository = CustomReportRepository(repo.pool, repo.tenant, repo.user)
    try:
        command = await repository.submit_report(request, correlation_id)
    except StudioNotFoundError as error:
        raise ApplicationError(status_code=404, code=ErrorCode.NOT_FOUND, message="Paper or format not found") from error
    except StudioConflictError as error:
        raise ApplicationError(status_code=409, code=ErrorCode.CONFLICT, message=str(error)) from error
    return ReportGenerationSubmission(job_id=command["id"], paper_id=request.paper_id,
        pipeline_version="custom_format_v1", format_id=request.format_id, format_revision=request.revision,
        idempotency_key=idempotency_key or str(request.request_id), status=public_job_status(command["status"]))
