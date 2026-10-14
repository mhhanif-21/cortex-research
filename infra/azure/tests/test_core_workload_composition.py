"""Release-gate checks for the Azure Core workload's production composition.

These tests parse only non-secret Bicep configuration, then pass its declared
production bindings through the real Core fail-closed guard. They do not open
network connections or read deployment credentials.
"""

from __future__ import annotations

from pathlib import Path

from core_service.infrastructure.supabase_runtime import validate_core_runtime_configuration


_AZURE_ROOT = Path(__file__).parents[1]
_WORKLOADS = _AZURE_ROOT / "modules" / "workloads.bicep"
_MAIN = _AZURE_ROOT / "main.bicep"
_RUNTIME_EXAMPLE = _AZURE_ROOT / "runtime.example.bicepparam"


def test_core_workload_bindings_pass_the_real_production_guard(monkeypatch) -> None:
    """Keep every Android/Core release capability behind its durable adapter."""

    source = _WORKLOADS.read_text(encoding="utf-8")
    capabilities = (
        "papers,triage,settings,library,model-routes,personalization-models,manual-arxiv,custom-search"
    )
    bindings = (
        "asyncpg-paper-daily,asyncpg-triage-audit,asyncpg-settings-configuration,"
        "asyncpg-report-library-notifications,asyncpg-model-routes,"
        "asyncpg-personalization-models-private-storage,asyncpg-manual-arxiv,"
        "asyncpg-custom-search"
    )

    assert f"value: '{capabilities}'" in source
    assert f"value: '{bindings}'" in source
    assert "name: 'CORE_PROVIDER_MODE'\n              value: 'arxiv'" in source
    assert "name: 'MANUAL_REPORT_DAILY_QUOTA'" in source
    assert "value: '${manualReportDailyQuota}'" in source
    assert "SUPABASE_JWT_SECRET" not in source
    assert "supabase-jwt-secret" not in source

    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", capabilities)
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", bindings)
    monkeypatch.setenv("CORE_PROVIDER_MODE", "arxiv")
    validate_core_runtime_configuration()


def test_manual_arxiv_quota_is_required_and_bounded_at_the_deployment_boundary() -> None:
    """Require an explicit finite policy instead of silently using a runtime default."""

    main_source = _MAIN.read_text(encoding="utf-8")
    workloads_source = _WORKLOADS.read_text(encoding="utf-8")
    runtime_example = _RUNTIME_EXAMPLE.read_text(encoding="utf-8")

    assert "param manualReportDailyQuota int" in main_source
    assert "manualReportDailyQuota: manualReportDailyQuota" in main_source
    assert "@minValue(1)" in workloads_source
    assert "@maxValue(100)" in workloads_source
    assert "param manualReportDailyQuota int" in workloads_source
    assert "param manualReportDailyQuota = 1" in runtime_example


def test_core_rollout_preserves_the_previous_healthy_revision_for_rollback() -> None:
    """Require a traffic-controlled rollout instead of replacing the rollback target."""

    workloads_source = _WORKLOADS.read_text(encoding="utf-8")

    assert "activeRevisionsMode: 'Multiple'" in workloads_source
    assert "param rollbackCoreRevisionName string = ''" in workloads_source
    assert "revisionName: rollbackCoreRevisionName" in workloads_source
    assert "traffic: coreIngressTraffic" in workloads_source


def test_core_readiness_uses_database_probe_and_liveness_stays_lightweight() -> None:
    """Azure distinguishes process liveness from database and schema readiness."""
    workloads_source = _WORKLOADS.read_text(encoding="utf-8")
    assert "path: '/health'" in workloads_source
    assert "path: '/ready'" in workloads_source
    assert "type: 'Liveness'" in workloads_source
    assert "type: 'Readiness'" in workloads_source
    assert "CORE_CORS_ALLOWED_ORIGINS" in workloads_source
