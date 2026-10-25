"""Penanganan error terpusat dan pemetaan kode status HTTP."""

from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from typing import Any, Dict, Optional

from contracts.errors import ErrorCode
from contracts.redaction import redact_sensitive_fields
from persistence.report_admission import ReportQuotaExceeded

from .context import request_context_var


class ApplicationError(Exception):
    """Error aplikasi dengan kode dari enum bersama dan status HTTP eksplisit."""

    def __init__(self, code: ErrorCode | str, message: str, status_code: int = 400, details: Optional[Dict[str, Any]] = None):
        """Menetapkan pesan dan metadata kegagalan ApplicationError dari parameter konstruktor."""
        self.code = code.value if isinstance(code, ErrorCode) else code
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)


class ApiErrorMapper:
    """Pemeta kesalahan domain menjadi respons JSON standar."""
    @staticmethod
    def to_response(error_code: ErrorCode | str, message: str, status_code: int, details: Optional[Dict[str, Any]] = None) -> JSONResponse:
        """Membangun respons JSON kesalahan beserta correlation id."""
        try:
            context = request_context_var.get()
            correlation_id = context.correlation_id
        except LookupError:
            correlation_id = "unknown"

        return JSONResponse(
            status_code=status_code,
            content={
                "error": {
                    "code": error_code.value if isinstance(error_code, ErrorCode) else error_code,
                    "message": message,
                    "correlation_id": correlation_id,
                    "details": redact_sensitive_fields(details or {})
                }
            }
        )


async def application_error_handler(request: Request, exc: ApplicationError):
    """Menangani ApplicationError menjadi respons JSON terstruktur."""
    return ApiErrorMapper.to_response(
        error_code=exc.code,
        message=exc.message,
        status_code=exc.status_code,
        details=exc.details
    )


async def report_quota_error_handler(request: Request, exc: ReportQuotaExceeded):
    """Mengembalikan penolakan kuota laporan tanpa membocorkan state internal."""
    return ApiErrorMapper.to_response(ErrorCode.QUOTA_EXHAUSTED, str(exc), 429)


async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Menangani kesalahan HTTP Starlette menjadi amplop kesalahan standar."""
    return ApiErrorMapper.to_response(
        error_code=ErrorCode.HTTP_ERROR,
        message=str(exc.detail),
        status_code=exc.status_code
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # Pydantic may place the original ValueError object in ``ctx.error``.
    # Error envelopes must remain JSON-safe and never expose implementation
    # objects while returning the validation result to the route client.
    """Menangani kesalahan validasi permintaan menjadi amplop kesalahan aman JSON."""
    errors = []
    first_msg = None
    for item in exc.errors():
        safe_item = dict(item)
        # ``ctx`` can retain a Python exception object (not JSON serializable).
        safe_item.pop("ctx", None)
        errors.append(safe_item)
        if not first_msg and safe_item.get("msg"):
            first_msg = safe_item["msg"]
    return ApiErrorMapper.to_response(
        error_code=ErrorCode.VALIDATION_ERROR,
        message=first_msg or "Request validation failed",
        status_code=422,
        details={"errors": errors}
    )


async def global_exception_handler(request: Request, exc: Exception):
    # Log the unhandled exception here
    """Menangani pengecualian tak terduga menjadi respons kesalahan internal."""
    return ApiErrorMapper.to_response(
        error_code=ErrorCode.INTERNAL_ERROR,
        message="An unexpected error occurred",
        status_code=500
    )
