"""Deterministic tests for the local terminal readiness contract.

These tests validate configuration decisions and redacted output only. They
never load the owner ``.env`` file, call Core, connect to PostgreSQL, or call a
live provider.

Traceability: AC-001/002/003, IC-JOB-001, OPS-RUN-001.
"""

from __future__ import annotations

import sys
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT / "scripts" / "tools"))

import terminal_readiness as readiness  # noqa: E402


def _valid_environment() -> dict[str, str]:
    """Return a synthetic, bounded live configuration without real secrets."""
    values = {
        "TERMINAL_EXECUTION_BOUNDARY": "docker",
        "DATABASE_URL": "postgresql://test-user:test-password@db:5432/test",
        "PROVIDER_MODE": "live",
        "LIVE_PROVIDER_SMOKE_ENABLED": "true",
        "LLM_GENERATION_ENABLED": "true",
        "AZURE_TRANSLATOR_ENABLED": "true",
        "RANKING_PROVIDER_ENABLED": "false",
        "TRANSLATION_FALLBACK_ENABLED": "false",
        "PROVIDER_QUOTA_FAIL_CLOSED": "true",
        "GEMINI_API_KEY": "synthetic-gemini-key",
        "GEMINI_MODEL": "synthetic-model",
        "AZURE_TRANSLATOR_API_KEY": "synthetic-translator-key",
        "AZURE_TRANSLATOR_ENDPOINT": "https://translator.example.test/",
        "AZURE_TRANSLATOR_REGION": "synthetic-region",
        "AZURE_TRANSLATOR_SOURCE_LANGUAGE": "en",
        "AZURE_TRANSLATOR_TARGET_LANGUAGE": "id",
        "AZURE_TRANSLATOR_MAX_CHARACTERS_PER_RUN": "20000",
        "AZURE_TRANSLATOR_MAX_REQUESTS_PER_RUN": "10",
        "AZURE_TRANSLATOR_TIMEOUT_SECONDS": "15",
        "AZURE_TRANSLATOR_MAX_RETRIES": "1",
        "AZURE_TRANSLATOR_COST_LIMIT_MINOR_PER_RUN": "1",
        "PROVIDER_COST_LIMIT_MINOR_PER_RUN": "1",
        "PROVIDER_COST_LIMIT_MINOR_PER_DAY": "1",
        "LLM_MAX_CALLS_PER_RUN": "30",
        "REPORT_MAX_ATTEMPTS_PER_DAY": "3",
        "REPORT_ATTEMPT_TIMEOUT_MINUTES": "30",
        "MAX_REPAIR_CYCLES": "3",
    }
    return values


def test_valid_live_environment_passes_configuration_gate() -> None:
    """A complete bounded configuration has no configuration blockers."""
    checks = readiness.check_environment(_valid_environment())

    assert all(check.status == "PASS" for check in checks)


def test_host_execution_is_blocked() -> None:
    """The command cannot silently bypass the Docker-first execution boundary."""
    values = _valid_environment()
    values.pop("TERMINAL_EXECUTION_BOUNDARY")

    checks = readiness.check_environment(values)

    boundary = next(check for check in checks if check.name == "docker_execution_boundary")
    assert boundary.status == "BLOCKED"
    assert "docker" in boundary.detail.lower()


def test_missing_secret_reports_only_variable_name() -> None:
    """Missing credentials are named without exposing any secret value."""
    values = _valid_environment()
    values["GEMINI_API_KEY"] = ""

    checks = readiness.check_environment(values)

    gemini = next(check for check in checks if check.name == "credential_gemini_api_key")
    assert gemini.status == "BLOCKED"
    assert "GEMINI_API_KEY" in gemini.detail
    assert "synthetic-gemini-key" not in gemini.detail


def test_mock_mode_is_blocked_for_real_terminal_acceptance() -> None:
    """Mock mode remains valid for safety tests but cannot pass owner readiness."""
    values = _valid_environment()
    values["PROVIDER_MODE"] = "mock"

    checks = readiness.check_environment(values)

    provider_mode = next(check for check in checks if check.name == "config_provider_mode")
    assert provider_mode.status == "BLOCKED"


def test_render_report_returns_blocked_exit_code_without_payloads(capsys) -> None:
    """Owner output is stable and contains only redacted readiness metadata."""
    exit_code = readiness.render_report(
        [
            readiness.ReadinessCheck("provider", "BLOCKED", "API key is missing"),
            readiness.ReadinessCheck("database", "PASS", "database probe passed"),
        ]
    )

    captured = capsys.readouterr().out
    assert exit_code == 2
    assert "status=BLOCKED" in captured
    assert "API key is missing" in captured
    assert "secret" not in captured.lower()
