"""Uji komposisi route dan isolasi binding antar aplikasi Core."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

import core_service.app as app_module
from core_service.api.dependencies import auth_deps_configured, set_auth_deps
from core_service.infrastructure.dashboard_runtime import get_dashboard_repo, set_dashboard_repo
from core_service.infrastructure.runtime_bindings import (
    bind_runtime_context,
    capture_runtime_bindings,
    legacy_runtime_bindings,
    reset_runtime_context,
)
from core_service.middleware.context import ContextMiddleware
from core_service.research_module import mount_research_module, unmount_research_module


def test_local_auth_bindings_preserve_both_dependencies_during_startup() -> None:
    """Memastikan capture startup mempertahankan verifier dan membership yang diinjeksi."""

    verifier, membership = object(), object()
    set_auth_deps(verifier, membership)  # type: ignore[arg-type]
    try:
        with capture_runtime_bindings() as bindings:
            bindings.update(legacy_runtime_bindings())
            assert bindings["token_verifier"] is verifier
            assert bindings["membership_repo"] is membership
            assert auth_deps_configured()
    finally:
        set_auth_deps(None, None)


def test_research_modules_mount_unmount_without_cross_app_routes() -> None:
    """Memastikan route capability dan pelepasan tetap terbatas pada app pemilik."""

    papers_app, manual_app = FastAPI(), FastAPI()
    papers_module = mount_research_module(papers_app, "production", frozenset({"papers"}))
    mount_research_module(manual_app, "production", frozenset({"manual-arxiv"}))

    papers_paths = set(papers_app.openapi()["paths"])
    manual_paths = set(manual_app.openapi()["paths"])
    assert "/v1/papers" in papers_paths
    assert "/v1/papers/manual" not in papers_paths
    assert "/v1/papers/manual" in manual_paths
    assert "/v1/daily-lists/{local_date}" not in manual_paths

    assert unmount_research_module(papers_app, papers_module)
    assert "/v1/papers" not in papers_app.openapi()["paths"]
    assert "/v1/papers/manual" in manual_app.openapi()["paths"]


def test_research_module_rejects_unknown_runtime_mode() -> None:
    """Menolak mode yang tidak dikenal agar composer tidak memilih route lokal diam-diam."""

    from core_service.research_module import create_research_module

    with pytest.raises(ValueError, match="runtime_mode"):
        create_research_module("unknown", frozenset())


def test_runtime_bindings_are_isolated_and_missing_keys_fail_closed() -> None:
    """Memastikan dua app membaca adapter masing-masing tanpa reset silang."""

    set_dashboard_repo(None)
    first_repository, second_repository = object(), object()
    with capture_runtime_bindings() as first_bindings:
        set_dashboard_repo(first_repository)  # type: ignore[arg-type]
    with capture_runtime_bindings() as second_bindings:
        set_dashboard_repo(second_repository)  # type: ignore[arg-type]

    first_token = bind_runtime_context(first_bindings)
    try:
        assert get_dashboard_repo() is first_repository
    finally:
        reset_runtime_context(first_token)

    second_token = bind_runtime_context(second_bindings)
    try:
        assert get_dashboard_repo() is second_repository
    finally:
        reset_runtime_context(second_token)

    empty_token = bind_runtime_context({})
    try:
        try:
            get_dashboard_repo()
        except RuntimeError as error:
            assert "not configured" in str(error)
        else:
            raise AssertionError("an app with a missing repository must fail closed")
    finally:
        reset_runtime_context(empty_token)
        set_dashboard_repo(None)


def test_context_middleware_resolves_each_asgi_apps_registry() -> None:
    """Memastikan request ASGI memakai adapter app-nya dan mengabaikan binding global."""

    def build_app(marker: str) -> FastAPI:
        """Membuat app kecil dengan satu binding dashboard khusus untuk request."""

        app = FastAPI()
        app.state.core_runtime_bindings = {
            "dashboard_repo": SimpleNamespace(marker=marker),
        }
        app.add_middleware(ContextMiddleware)

        @app.get("/binding")
        async def read_binding() -> dict[str, str]:
            """Mengembalikan penanda repository yang dipilih konteks request."""

            return {"marker": get_dashboard_repo().marker}

        return app

    set_dashboard_repo(SimpleNamespace(marker="global"))  # type: ignore[arg-type]
    first_app, second_app = build_app("first"), build_app("second")
    try:
        with TestClient(first_app) as first_client, TestClient(second_app) as second_client:
            assert first_client.get("/binding").json() == {"marker": "first"}
            assert second_client.get("/binding").json() == {"marker": "second"}
    finally:
        set_dashboard_repo(None)


def test_production_app_has_fail_closed_registry_before_lifespan(monkeypatch) -> None:
    """Memastikan production tidak memakai binding global sebelum startup selesai."""

    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "papers")
    monkeypatch.setenv("CORE_CORS_ALLOWED_ORIGINS", "https://core.test")
    app = app_module.create_app()

    assert app.state.core_runtime_bindings == {}


@pytest.mark.asyncio
async def test_app_lifespans_keep_runtime_bindings_after_peer_shutdown(monkeypatch) -> None:
    """Memastikan startup kedua tidak mengganti adapter dan shutdown pertama tidak menghapusnya."""

    dashboards = [object(), object()]
    verifiers = [object(), object()]
    memberships = [object(), object()]
    index = 0

    async def configure(mode: str, capabilities: frozenset[str]) -> None:
        nonlocal index
        set_dashboard_repo(dashboards[index])  # type: ignore[arg-type]
        set_auth_deps(verifiers[index], memberships[index])  # type: ignore[arg-type]
        index += 1
        return None

    monkeypatch.setattr(app_module, "configure_core_runtime_from_environment", configure)
    monkeypatch.setenv("CORE_RUNTIME_MODE", "test")
    first_app, second_app = app_module.create_app(), app_module.create_app()

    async with first_app.router.lifespan_context(first_app):
        first_bindings = first_app.state.core_runtime_bindings
        async with second_app.router.lifespan_context(second_app):
            second_bindings = second_app.state.core_runtime_bindings
            assert first_bindings["dashboard_repo"] is dashboards[0]
            assert second_bindings["dashboard_repo"] is dashboards[1]
            assert first_bindings["token_verifier"] is verifiers[0]
            assert second_bindings["token_verifier"] is verifiers[1]
        assert second_app.state.core_runtime_bindings == {}
        assert first_app.state.core_runtime_bindings["dashboard_repo"] is dashboards[0]
