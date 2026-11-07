"""Router generate batch daftar harian dengan semantik exclusion Keputusan 1."""

from persistence.format_studio import StudioNotFoundError, StudioConflictError
from datetime import date
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Path

from contracts.api.v1.daily_generation import DailyListGenerateRequest, DailyListGenerateResponse
from contracts.auth import TenantScope
from contracts.context import RequestContext
from contracts.errors import ErrorCode
from core_service.api.dependencies import get_request_context, require_active_tenant
from core_service.domain.daily_list_generation import (
    DailyListGenerationConflictError,
    DailyListGenerationNotConfiguredError,
    DailyListNotFoundError,
    DailyListUnknownPaperError,
    get_daily_list_generation_repo,
)
from core_service.middleware.errors import ApplicationError


router = APIRouter(prefix="/v1", tags=["papers"])


@router.post("/daily-lists/{local_date}/generate", response_model=DailyListGenerateResponse)
async def generate_daily_list_reports(
    request: DailyListGenerateRequest,
    local_date: date = Path(...),
    x_idempotency_key: str | None = Header(None, alias="X-Idempotency-Key"),
    context: RequestContext = Depends(get_request_context),
    scope: TenantScope = Depends(require_active_tenant),
):
    """Menghasilkan laporan untuk paper terpilih dan mengecualikan sisanya."""

    try:
        paper_ids = [UUID(value) for value in request.paper_ids]
    except (TypeError, ValueError) as exc:
        raise ApplicationError(
            code=ErrorCode.VALIDATION_ERROR, message="paper_ids must be UUID values", status_code=422
        ) from exc
    idempotency_key = x_idempotency_key.strip() if x_idempotency_key else str(uuid4())
    try:
        return await get_daily_list_generation_repo().generate(
            tenant_id=scope.tenant_id,
            user_id=context.principal.user_id,
            local_date=local_date,
            paper_ids=paper_ids,
            pipeline_version=request.pipeline_version,
            **({"format_id": request.format_id, "format_revision": request.format_revision} if request.format_id else {}),
            idempotency_key=idempotency_key,
            correlation_id=context.correlation_id,
        )
    except StudioNotFoundError as error:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message="Paper or format not found", status_code=404) from error
    except StudioConflictError as error:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(error), status_code=409) from error
    except DailyListNotFoundError as exc:
        raise ApplicationError(code=ErrorCode.NOT_FOUND, message=str(exc), status_code=404) from exc
    except DailyListUnknownPaperError as exc:
        raise ApplicationError(code=ErrorCode.VALIDATION_ERROR, message=str(exc), status_code=422) from exc
    except DailyListGenerationConflictError as exc:
        raise ApplicationError(code=ErrorCode.CONFLICT, message=str(exc), status_code=409) from exc
    except DailyListGenerationNotConfiguredError as exc:
        raise ApplicationError(code=ErrorCode.UNAVAILABLE, message=str(exc), status_code=503) from exc


__all__ = ["router"]
