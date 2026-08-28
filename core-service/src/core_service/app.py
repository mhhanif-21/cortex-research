from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from .middleware.context import ContextMiddleware
from .middleware.errors import (
    ApplicationError,
    application_error_handler,
    http_exception_handler,
    validation_exception_handler,
    global_exception_handler,
)
from .api import health, settings, papers, sync, jobs, reports
from .infrastructure.supabase_runtime import (
    configure_core_runtime_from_environment,
    reset_core_runtime,
)


@asynccontextmanager
async def _lifespan(_: FastAPI):
    """Bind auth, membership, and report persistence to Supabase when configured."""

    pool = await configure_core_runtime_from_environment()
    try:
        yield
    finally:
        if pool is not None:
            await pool.close()
            reset_core_runtime()


def create_app() -> FastAPI:
    """Factory function to create the FastAPI application."""
    app = FastAPI(
        title="Core Service",
        description="Cortex Research Core Service API",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=_lifespan,
    )

    # Middleware registration
    # Note: Middlewares are executed in reverse order of addition.
    app.add_middleware(ContextMiddleware)
    
    # Exception handlers registration
    app.add_exception_handler(ApplicationError, application_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, global_exception_handler)

    # Routers
    app.include_router(health.router, tags=["public"])
    app.include_router(settings.router)
    app.include_router(papers.router)
    app.include_router(sync.router)
    app.include_router(jobs.router)
    app.include_router(reports.router)

    return app
