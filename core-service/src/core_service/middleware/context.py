"""Middleware penyedia correlation id dan konteks permintaan."""

import uuid
from dataclasses import dataclass
from contextvars import ContextVar
from typing import Optional
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


@dataclass
class RequestContext:
    """Konteks permintaan berisi correlation id dan identitas pemanggil."""
    correlation_id: str
    principal_id: Optional[str] = None
    role: Optional[str] = None


request_context_var: ContextVar[RequestContext] = ContextVar("request_context")


class ContextMiddleware(BaseHTTPMiddleware):
    """
    Middleware to establish the RequestContext.
    Extracts or generates X-Correlation-ID.
    Authentication logic (principal_id, role) will be populated by subsequent middlewares/dependencies.
    """
    async def dispatch(self, request: Request, call_next):
        """Menyisipkan correlation id dan konteks permintaan ke setiap respons."""
        correlation_id = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
        context = RequestContext(correlation_id=correlation_id)
        
        token = request_context_var.set(context)
        
        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = context.correlation_id
            return response
        finally:
            request_context_var.reset(token)


def get_request_context() -> RequestContext:
    """Helper to get the current request context."""
    return request_context_var.get()
