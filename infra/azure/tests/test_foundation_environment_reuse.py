"""Memastikan foundation production dapat memakai ACA bersama tanpa mutasi konfigurasi."""

from pathlib import Path


_AZURE_ROOT = Path(__file__).parents[1]
_MAIN = (_AZURE_ROOT / "main.bicep").read_text(encoding="utf-8")
_FOUNDATION = (_AZURE_ROOT / "modules" / "foundation.bicep").read_text(encoding="utf-8")
_ENVIRONMENT = (_AZURE_ROOT / "modules" / "container_apps_environment.bicep").read_text(encoding="utf-8")


def test_foundation_reuses_existing_environment_without_declaring_an_update() -> None:
    """ID environment diteruskan sebagai output saat resource environment baru tidak dibuat."""
    assert "param existingContainerAppsEnvironmentId string = ''" in _MAIN
    assert "existingContainerAppsEnvironmentId: existingContainerAppsEnvironmentId" in _MAIN
    assert "module containerAppsEnvironment 'modules/container_apps_environment.bicep' = if (empty(existingContainerAppsEnvironmentId))" in _MAIN
    assert "resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2022-10-01' = if (empty(existingContainerAppsEnvironmentId))" in _FOUNDATION
    assert "containerAppsEnvironment!.outputs.environmentId" in _MAIN
    assert "resource environment 'Microsoft.App/managedEnvironments@2024-03-01'" in _ENVIRONMENT
    assert "resource existingContainerAppsEnvironment" not in _ENVIRONMENT
    assert "output logAnalyticsId string = empty(existingContainerAppsEnvironmentId)" in _FOUNDATION
