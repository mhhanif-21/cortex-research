"""Release-gate checks for the Azure Worker Job's production composition.

The Worker test runs the existing runtime guard with the exact non-secret
bindings declared in Bicep. It proves the deployment cannot select a mock
provider path while the live-provider gate is disabled.
"""

from __future__ import annotations

from pathlib import Path

from compute_worker import job_runner
from compute_worker.job_runner import validate_worker_runtime_configuration


_WORKLOADS = Path(__file__).parents[1] / "modules" / "workloads.bicep"
_JOB_RUNNER = Path(job_runner.__file__)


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
    assert "var geminiInactivitySelectionEnabled = enableLiveProviders ? 'true' : 'false'" in source
    assert (
        "name: 'GEMINI_INACTIVITY_SELECTION_ENABLED'\n"
        "              value: geminiInactivitySelectionEnabled"
    ) in source
    assert (
        "name: 'TERMINAL_LIVE_GEMINI_APPROVED'\n"
        "              value: liveGeminiApproved"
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


def test_worker_uses_one_event_driven_keda_execution_for_queue_depth() -> None:
    """A single bounded Worker prevents Supabase session-pool exhaustion."""

    source = _WORKLOADS.read_text(encoding="utf-8")

    assert "triggerType: 'Event'" in source
    assert "pollingInterval: workerKedaPollingInterval" in source
    assert "maxExecutions: 1" in source
    assert "type: 'postgresql'" in source
    assert "status IN (\\'queued\\', \\'retryable\\')" in source


def test_worker_claim_pool_is_bounded_for_supabase_session_mode() -> None:
    source = _JOB_RUNNER.read_text(encoding="utf-8")

    assert "asyncpg.create_pool(database_url, min_size=1, max_size=2)" in source
