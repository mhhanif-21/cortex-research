"""Release-gate checks for the Azure Worker Job's production composition.

The Worker test runs the existing runtime guard with the exact non-secret
bindings declared in Bicep. It proves the deployment cannot select a mock
provider path while the live-provider gate is disabled.
"""

from __future__ import annotations

from pathlib import Path

from compute_worker.job_runner import validate_worker_runtime_configuration


_WORKLOADS = Path(__file__).parents[1] / "modules" / "workloads.bicep"


def test_worker_workload_bindings_pass_the_real_production_guard(monkeypatch) -> None:
    """Require durable daily, autonomous, personalization, and report adapters."""

    source = _WORKLOADS.read_text(encoding="utf-8")
    capabilities = (
        "daily-discovery,inactivity-autonomous-generation,personalization-inference,"
        "report-v2-private-assets"
    )
    bindings = (
        "asyncpg-job-queue-daily-discovery,asyncpg-personalization-inference,"
        "asyncpg-v2-report-private-assets"
    )

    assert "var providerMode = enableLiveProviders ? 'gemini' : 'disabled'" in source
    assert "var geminiDailyRankingEnabled = enableLiveProviders ? 'true' : 'false'" in source
    assert (
        "name: 'GEMINI_DAILY_RANKING_ENABLED'\n"
        "              value: geminiDailyRankingEnabled"
    ) in source
    assert "mock" not in source.casefold()
    assert f"value: '{capabilities}'" in source
    assert f"value: '{bindings}'" in source

    monkeypatch.setenv("WORKER_RUNTIME_MODE", "production")
    monkeypatch.setenv("WORKER_ENABLED_CAPABILITIES", capabilities)
    monkeypatch.setenv("WORKER_REPOSITORY_BINDING", bindings)
    monkeypatch.setenv("PROVIDER_MODE", "gemini")
    monkeypatch.setenv("SUPABASE_URL", "https://runtime.example.invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-value")
    validate_worker_runtime_configuration()
