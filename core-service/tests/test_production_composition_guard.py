"""Structural and configuration checks for the Core production root."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from core_service.infrastructure.supabase_runtime import (
    RuntimeConfigurationError,
    validate_core_runtime_configuration,
)
from contracts.api.v1.model_routes import ModelRoute


def test_production_rejects_fake_repository_binding(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "fake-repository")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "gemini")

    with pytest.raises(RuntimeConfigurationError, match="mock/fake/in-memory"):
        validate_core_runtime_configuration()


def test_production_rejects_mock_provider_binding(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "supabase-postgresql")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "mock")

    with pytest.raises(RuntimeConfigurationError, match="mock/fake/in-memory"):
        validate_core_runtime_configuration()


def test_production_paper_capability_requires_its_asyncpg_binding(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "supabase-postgresql")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "papers")

    with pytest.raises(RuntimeConfigurationError, match="requires asyncpg-paper-daily"):
        validate_core_runtime_configuration()


def test_production_paper_capability_accepts_asyncpg_and_rejects_mock(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "papers")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily")

    validate_core_runtime_configuration()

    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "mock-paper")
    with pytest.raises(RuntimeConfigurationError, match="mock/fake/in-memory"):
        validate_core_runtime_configuration()


def test_production_triage_requires_durable_binding_and_is_only_then_exposed(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "papers,triage")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
    with pytest.raises(RuntimeConfigurationError, match="asyncpg-triage-audit"):
        validate_core_runtime_configuration()

    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily,asyncpg-triage-audit")
    validate_core_runtime_configuration()
    app = __import__("core_service.app", fromlist=["create_app"]).create_app()
    assert "/v1/papers/{paper_id}/triage" in app.openapi()["paths"]


def test_production_settings_capability_requires_asyncpg_and_is_only_then_exposed(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "settings")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily")
    with pytest.raises(RuntimeConfigurationError, match="asyncpg-settings-configuration"):
        validate_core_runtime_configuration()

    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-settings-configuration")
    validate_core_runtime_configuration()
    app = __import__("core_service.app", fromlist=["create_app"]).create_app()
    paths = app.openapi()["paths"]
    assert "/v1/settings" in paths
    assert "/v1/settings/goals" in paths
    assert "/v1/settings/categories/{category_id}" in paths
    assert "/v1/settings/topics" in paths
    assert "/v1/settings/topics/{category_id}/pin" in paths
    assert "/v1/settings/plans" in paths
    assert "/v1/settings/effective-topics" in paths


def test_undurable_capability_fails_startup_and_is_not_exposed(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "reports")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")

    with pytest.raises(RuntimeConfigurationError, match="no durable adapter binding"):
        validate_core_runtime_configuration()

    app = __import__("core_service.app", fromlist=["create_app"]).create_app()
    assert "/v1/reports" not in app.openapi()["paths"]


def test_core_composition_root_calls_the_fail_closed_guard() -> None:
    root = Path(__file__).parents[1] / "src" / "core_service" / "app.py"
    runtime = Path(__file__).parents[1] / "src" / "core_service" / "infrastructure" / "supabase_runtime.py"

    assert "configure_core_runtime_from_environment" in root.read_text(encoding="utf-8")
    assert "validate_core_runtime_configuration()" in runtime.read_text(encoding="utf-8")
    assert "from .api import health, paper_reads" in root.read_text(encoding="utf-8")


def test_production_exposes_only_durable_paper_daily_routes(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "papers")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")

    openapi = __import__("core_service.app", fromlist=["create_app"]).create_app().openapi()
    schema = ModelRoute.model_json_schema()

    assert openapi["openapi"].startswith("3.")
    assert "/v1/papers" in openapi["paths"]
    assert "/v1/daily-lists/{local_date}" in openapi["paths"]
    assert "/v1/papers/{paper_id}/triage" not in openapi["paths"]
    assert "/v1/settings" not in openapi["paths"]
    assert schema["additionalProperties"] is False


def test_production_composition_does_not_import_legacy_paper_router(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "papers")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
    sys.modules.pop("core_service.api.papers", None)

    __import__("core_service.app", fromlist=["create_app"]).create_app()

    assert "core_service.api.papers" not in sys.modules


def test_production_manual_arxiv_uses_durable_binding_and_live_adapter(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "manual-arxiv")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-manual-arxiv")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "arxiv")

    validate_core_runtime_configuration()
    app = __import__("core_service.app", fromlist=["create_app"]).create_app()
    runtime = Path(__file__).parents[1] / "src" / "core_service" / "infrastructure" / "manual_arxiv_runtime.py"

    assert "/v1/papers/manual" in app.openapi()["paths"]
    assert "ArxivLiveMetadataAdapter" in runtime.read_text(encoding="utf-8")
    assert "MockArxivAdapter" not in runtime.read_text(encoding="utf-8")
