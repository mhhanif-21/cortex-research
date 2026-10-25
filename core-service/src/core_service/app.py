"""Factory aplikasi FastAPI layanan inti dan komposisi router."""

from contextlib import AsyncExitStack, asynccontextmanager
import os
import httpx
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .middleware.context import ContextMiddleware
from .middleware.errors import (
    ApplicationError,
    application_error_handler,
    http_exception_handler,
    validation_exception_handler,
    global_exception_handler,
    report_quota_error_handler,
)
from .api import health
from .infrastructure.supabase_runtime import (
    core_runtime_mode,
    configure_core_runtime_from_environment,
    enabled_core_capabilities,
)
from .infrastructure.runtime_bindings import (
    capture_runtime_bindings,
    legacy_runtime_bindings,
)
from .research_module import mount_research_module


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """Mengikat runtime khusus aplikasi dan menutup pool miliknya saat shutdown."""

    mode = app.state.core_runtime_mode
    async with AsyncExitStack() as resources:
        client = None
        if mode == "production" and "library" in app.state.enabled_core_capabilities:
            client = await resources.enter_async_context(httpx.AsyncClient(timeout=10.0))
        with capture_runtime_bindings() as bindings:
            if mode != "production":
                bindings.update(legacy_runtime_bindings())
            kwargs = {"http_client": client} if client is not None else {}
            pool = await configure_core_runtime_from_environment(
                mode, app.state.enabled_core_capabilities, **kwargs
            )
        if pool is not None:
            resources.push_async_callback(pool.close)
            bindings["database_pool"] = pool
        app.state.core_runtime_bindings = bindings
        try:
            if pool is not None:
                try:
                    from .infrastructure.daily_schedule_coordinator import reconcile_all_active_schedules
                    await reconcile_all_active_schedules(pool)
                except Exception as exc:
                    import logging
                    logging.getLogger(__name__).warning("Failed to reconcile daily schedules on startup: %s", exc)
            yield
        finally:
            app.state.core_runtime_bindings = {}


def create_app() -> FastAPI:
    """Membuat aplikasi FastAPI dengan mode dan capability yang dibekukan."""
    app = FastAPI(
        title="Core Service",
        description="Cortex Research Core Service API",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=_lifespan,
    )
    runtime_mode = core_runtime_mode()
    capabilities = enabled_core_capabilities()
    app.state.core_runtime_mode = runtime_mode
    app.state.enabled_core_capabilities = capabilities
    if runtime_mode == "production":
        app.state.core_runtime_bindings = {}

    # Middleware dijalankan dalam urutan terbalik dari waktu pendaftaran.
    app.add_middleware(ContextMiddleware)

    # Handler exception dipasang agar seluruh error memakai envelope API.
    app.add_exception_handler(ApplicationError, application_error_handler)
    from persistence.report_admission import ReportQuotaExceeded
    app.add_exception_handler(ReportQuotaExceeded, report_quota_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, global_exception_handler)

    app.include_router(health.router, tags=["public"])
    mount_research_module(app, runtime_mode, capabilities)
    origins = _configured_cors_origins(runtime_mode)
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "X-Correlation-ID",
                "X-Idempotency-Key",
            ],
        )

    return app


def _configured_cors_origins(runtime_mode: str) -> list[str]:
    """Memvalidasi allowlist origin CORS sebelum aplikasi menerima request."""
    raw_origins = os.getenv("CORE_CORS_ALLOWED_ORIGINS", "")
    origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
    if runtime_mode == "production" and not origins:
        raise RuntimeError("CORE_CORS_ALLOWED_ORIGINS must be configured in production")
    for origin in origins:
        parsed = urlsplit(origin)
        if (
            "*" in origin
            or any(character.isspace() for character in origin)
            or "?" in origin
            or "#" in origin
            or parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            raise RuntimeError("CORE_CORS_ALLOWED_ORIGINS must contain valid HTTP(S) origins")
        try:
            parsed.port
        except ValueError as exc:
            raise RuntimeError("CORE_CORS_ALLOWED_ORIGINS contains an invalid port") from exc
    return list(dict.fromkeys(origins))
