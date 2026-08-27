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
from .domain.report_pipeline_repository import (
    configure_report_pipeline_repo_from_environment,
    set_report_pipeline_repo,
)


@asynccontextmanager
async def _lifespan(_: FastAPI):
    """Bind the versioned report API to Supabase when runtime DB config exists."""

    pool = await configure_report_pipeline_repo_from_environment()
    try:
        yield
    finally:
        if pool is not None:
            await pool.close()
            set_report_pipeline_repo(None)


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
