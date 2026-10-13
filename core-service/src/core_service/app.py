"""Factory aplikasi FastAPI layanan inti dan komposisi router."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .middleware.context import ContextMiddleware
from .middleware.errors import (
    ApplicationError,
    application_error_handler,
    http_exception_handler,
    validation_exception_handler,
    global_exception_handler,
)
from .api import health, paper_reads
from .infrastructure.supabase_runtime import (
    core_runtime_mode,
    configure_core_runtime_from_environment,
    enabled_core_capabilities,
    reset_core_runtime,
)


@asynccontextmanager
async def _lifespan(_: FastAPI):
    """Bind auth, membership, and report persistence to Supabase when configured."""

    pool = await configure_core_runtime_from_environment()
    if pool is not None:
        try:
            from .infrastructure.daily_schedule_coordinator import reconcile_all_active_schedules
            await reconcile_all_active_schedules(pool)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("Failed to reconcile daily schedules on startup: %s", exc)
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
    if core_runtime_mode() == "production":
        # Production mounts only capabilities with an explicit durable binding.
        # Incomplete legacy capability routers remain unavailable until their
        # own task binds a PostgreSQL adapter and enables them explicitly.
        if "papers" in enabled_core_capabilities():
            app.include_router(paper_reads.router)
            from .api import dashboard

            app.include_router(dashboard.router)
            from .api import daily_generation

            app.include_router(daily_generation.router)
        if "triage" in enabled_core_capabilities():
            from .api import papers

            app.include_router(papers.router)
        if "settings" in enabled_core_capabilities():
            from .api import settings

            app.include_router(settings.router)
        if "model-routes" in enabled_core_capabilities():
            from .api import model_routes

            app.include_router(model_routes.router)
        if "personalization-models" in enabled_core_capabilities():
            from .api import personalization_models

            app.include_router(personalization_models.router)
        if "manual-arxiv" in enabled_core_capabilities():
            from .api import manual_arxiv
            app.include_router(manual_arxiv.router)
        if "custom-search" in enabled_core_capabilities():
            from .api import custom_search
            app.include_router(custom_search.router)
        if "library" in enabled_core_capabilities():
            from .api import reports, notifications, report_formats
            app.include_router(reports.router)
            app.include_router(notifications.router)
            app.include_router(report_formats.router)
    else:
        from .api import (
            settings,
            papers,
            sync,
            jobs,
            reports,
            model_routes,
            personalization_models,
            custom_search,
            manual_arxiv,
            notifications,
            daily_generation,
            report_formats,
        )

        app.include_router(settings.router)
        app.include_router(paper_reads.router)
        from .api import dashboard

        app.include_router(dashboard.router)
        app.include_router(papers.router)
        app.include_router(daily_generation.router)
        app.include_router(sync.router)
        app.include_router(jobs.router)
        app.include_router(reports.router)
        app.include_router(report_formats.router)
        app.include_router(model_routes.router)
        app.include_router(personalization_models.router)
        app.include_router(custom_search.router)
        app.include_router(manual_arxiv.router)
        app.include_router(notifications.router)

    return app
