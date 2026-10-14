"""Middleware penyedia correlation id dan konteks permintaan."""

import uuid
from dataclasses import dataclass
from contextvars import ContextVar
from typing import Optional
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from core_service.infrastructure.runtime_bindings import (
    bind_runtime_context,
    reset_runtime_context,
)


@dataclass
class RequestContext:
    """Konteks permintaan berisi correlation id dan identitas pemanggil."""
    correlation_id: str
    principal_id: Optional[str] = None
    role: Optional[str] = None


request_context_var: ContextVar[RequestContext] = ContextVar("request_context")


class ContextMiddleware(BaseHTTPMiddleware):
    """Menyediakan correlation id dan binding runtime app-scoped selama request."""
    async def dispatch(self, request: Request, call_next):
        """Menyisipkan correlation id dan konteks permintaan ke setiap respons."""
        correlation_id = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
        context = RequestContext(correlation_id=correlation_id)

        token = request_context_var.set(context)
        runtime_token = bind_runtime_context(
            getattr(request.app.state, "core_runtime_bindings", None)
        )

        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = context.correlation_id
            return response
        finally:
            reset_runtime_context(runtime_token)
            request_context_var.reset(token)


def get_request_context() -> RequestContext:
    """Mengambil konteks request yang sedang berjalan."""
    return request_context_var.get()
