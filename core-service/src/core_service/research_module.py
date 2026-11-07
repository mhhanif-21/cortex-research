"""Komposisi route riset berdasarkan runtime dan capability yang eksplisit."""

from __future__ import annotations

from fastapi import APIRouter, FastAPI


def create_research_module(runtime_mode: str, enabled_capabilities: frozenset[str]) -> APIRouter:
    """Membangun router riset baru tanpa menyimpan konfigurasi antar aplikasi."""

    if runtime_mode not in {"local", "test", "production"}:
        raise ValueError("runtime_mode must be local, test, or production")
    router = APIRouter()
    if runtime_mode == "production":
        _include_production_routes(router, enabled_capabilities)
    else:
        _include_local_routes(router)
    return router


def mount_research_module(
    app: FastAPI, runtime_mode: str, enabled_capabilities: frozenset[str]
) -> APIRouter:
    """Memasang router research baru dan mencatat route untuk pelepasan terarah."""

    module = create_research_module(runtime_mode, enabled_capabilities)
    existing = {id(route) for route in app.router.routes}
    app.include_router(module)
    mounted = [route for route in app.router.routes if id(route) not in existing]
    mounts = getattr(app.state, "research_module_mounts", {})
    mounts[id(module)] = mounted
    app.state.research_module_mounts = mounts
    app.openapi_schema = None
    return module


def unmount_research_module(app: FastAPI, module: APIRouter) -> bool:
    """Melepas hanya route yang dipasang oleh instance module yang diberikan."""

    mounts = getattr(app.state, "research_module_mounts", {})
    mounted = mounts.pop(id(module), None)
    if mounted is None:
        return False
    mounted_ids = {id(route) for route in mounted}
    app.router.routes = [route for route in app.router.routes if id(route) not in mounted_ids]
    app.openapi_schema = None
    return True


def _include_production_routes(router: APIRouter, capabilities: frozenset[str]) -> None:
    """Memasang hanya route dengan adapter durable yang sudah diizinkan guard."""

    if "papers" in capabilities:
        from core_service.api import dashboard, daily_generation, paper_reads

        router.include_router(paper_reads.router)
        router.include_router(dashboard.router)
        router.include_router(daily_generation.router)
    if "triage" in capabilities:
        from core_service.api import papers

        router.include_router(papers.router)
    if "settings" in capabilities:
        from core_service.api import settings

        router.include_router(settings.router)
    if "model-routes" in capabilities:
        from core_service.api import model_routes

        router.include_router(model_routes.router)
    if "personalization-models" in capabilities:
        from core_service.api import personalization_models

        router.include_router(personalization_models.router)
    if "manual-arxiv" in capabilities:
        from core_service.api import manual_arxiv

        router.include_router(manual_arxiv.router)
    if "custom-search" in capabilities:
        from core_service.api import custom_search

        router.include_router(custom_search.router)
    if "library" in capabilities:
        from core_service.api import notifications, report_formats, reports, format_studio, custom_report_formats

        router.include_router(reports.router)
        router.include_router(notifications.router)
        router.include_router(report_formats.router)
        router.include_router(format_studio.router)
        router.include_router(custom_report_formats.router)


def _include_local_routes(router: APIRouter) -> None:
    """Memasang kumpulan route lengkap untuk runtime lokal yang kompatibel."""

    from core_service.api import (
        custom_search,
        daily_generation,
        jobs,
        manual_arxiv,
        model_routes,
        notifications,
        papers,
        personalization_models,
        report_formats,
        reports,
        settings,
        sync,
    )

    from core_service.api import dashboard, paper_reads
    from core_service.api import format_studio, custom_report_formats

    for route in (
        settings.router,
        paper_reads.router,
        dashboard.router,
        papers.router,
        daily_generation.router,
        sync.router,
        jobs.router,
        reports.router,
        report_formats.router,
        model_routes.router,
        personalization_models.router,
        custom_search.router,
        manual_arxiv.router,
        notifications.router,
        format_studio.router,
        custom_report_formats.router,
    ):
        router.include_router(route)
