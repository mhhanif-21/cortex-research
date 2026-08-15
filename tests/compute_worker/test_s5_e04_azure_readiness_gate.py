"""Deterministic S5-E04 audit for the Azure construction boundary.

This suite validates only repository-local, fail-closed evidence.  It never
loads ``.env``, calls Azure/Gemini, resolves a provider credential, or treats a
local configuration template as proof of external Azure readiness.

Traceability: S5-E04, AZURE-CON-001, OPS-RUN-001, DEL-CICD-001,
SEC-RUN-001, OPS-COST-001, LLD-007/008, and UCN-DES-CON-001.
"""

from __future__ import annotations

from pathlib import Path

import pytest


REPOSITORY_ROOT = Path(__file__).parents[2]
ENV_EXAMPLE = REPOSITORY_ROOT / ".env.example"
COMPOSE_FILE = REPOSITORY_ROOT / "docker-compose.yml"
CORE_DOCKERFILE = REPOSITORY_ROOT / "core-service" / "Dockerfile"
WORKER_DOCKERFILE = REPOSITORY_ROOT / "compute-worker" / "Dockerfile"

FAIL_CLOSED_FLAGS = {
    "LIVE_PROVIDER_SMOKE_ENABLED": "false",
    "LLM_GENERATION_ENABLED": "false",
    "RANKING_PROVIDER_ENABLED": "false",
    "TRANSLATION_FALLBACK_ENABLED": "false",
    "TRAINING_ENABLED": "false",
    "SUMMARY_ENABLED": "false",
    "AZURE_TRANSLATOR_ENABLED": "false",
    "PROVIDER_QUOTA_FAIL_CLOSED": "true",
}

REQUIRED_AZURE_KEYS = {
    "AZURE_LOG_LEVEL",
    "AZURE_LOG_RETENTION_DAYS",
    "AZURE_LOG_DAILY_INGESTION_CAP_GB",
    "AZURE_BUDGET_ALERT_THRESHOLDS",
    "AZURE_CLEANUP_ENABLED",
    "AZURE_TRANSLATOR_ENABLED",
    "AZURE_TRANSLATOR_AUTH_MODE",
    "AZURE_TRANSLATOR_ENDPOINT",
    "AZURE_TRANSLATOR_API_KEY",
    "AZURE_TRANSLATOR_REGION",
    "AZURE_TRANSLATOR_SOURCE_LANGUAGE",
    "AZURE_TRANSLATOR_TARGET_LANGUAGE",
    "AZURE_TRANSLATOR_MAX_CHARACTERS_PER_RUN",
    "AZURE_TRANSLATOR_MAX_REQUESTS_PER_RUN",
    "AZURE_TRANSLATOR_TIMEOUT_SECONDS",
    "AZURE_TRANSLATOR_MAX_RETRIES",
    "AZURE_TRANSLATOR_CACHE_ENABLED",
    "AZURE_TRANSLATOR_COST_LIMIT_MINOR_PER_RUN",
}

SENSITIVE_TEMPLATE_KEYS = {
    "SUPABASE_KEY",
    "SUPABASE_JWT_SECRET",
    "UNDO_SECRET_KEY",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "AZURE_TRANSLATOR_API_KEY",
}


def _parse_env_template() -> dict[str, str]:
    """Parse active template assignments without reading the owner `.env` file."""
    if not ENV_EXAMPLE.is_file():
        pytest.fail(".env.example is required for the S5-E04 configuration audit")

    values: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key] = value
    return values


def test_s5_e04_provider_defaults_are_fail_closed() -> None:
    """Local/CI defaults cannot enable a live or paid provider path."""
    values = _parse_env_template()

    for key, expected in FAIL_CLOSED_FLAGS.items():
        assert values.get(key) == expected, f"{key} must remain {expected!r}"

    assert values.get("PROVIDER_MODE") == "mock"
    assert values.get("AZURE_TRANSLATOR_SOURCE_LANGUAGE") == "en"
    assert values.get("AZURE_TRANSLATOR_TARGET_LANGUAGE") == "id"
    assert values.get("AZURE_TRANSLATOR_CACHE_ENABLED") == "true"
    assert values.get("AZURE_TRANSLATOR_MAX_CHARACTERS_PER_RUN") == "0"
    assert values.get("AZURE_TRANSLATOR_MAX_REQUESTS_PER_RUN") == "0"
    assert values.get("AZURE_TRANSLATOR_COST_LIMIT_MINOR_PER_RUN") == "0"


def test_s5_e04_azure_contract_has_bounded_configuration_keys() -> None:
    """The template exposes operational controls without enabling execution."""
    values = _parse_env_template()

    assert REQUIRED_AZURE_KEYS <= values.keys()
    assert values["AZURE_TRANSLATOR_AUTH_MODE"] in {"local_api_key", "managed_identity"}
    assert values["AZURE_LOG_DAILY_INGESTION_CAP_GB"] != ""
    assert values["AZURE_BUDGET_ALERT_THRESHOLDS"] == "25,50,75,100"
    assert values["AZURE_CLEANUP_ENABLED"] == "true"


def test_s5_e04_template_secrets_are_placeholders_only() -> None:
    """No real provider or backend secret may be embedded in the template."""
    values = _parse_env_template()

    for key in SENSITIVE_TEMPLATE_KEYS:
        value = values.get(key)
        assert value is not None, f"missing secret-boundary key: {key}"
        assert value.startswith("replace-with-"), f"non-placeholder value in {key}"


def test_s5_e04_runtime_boundary_is_present_and_non_http_worker_is_used() -> None:
    """Compose keeps Core and the bounded Worker Job as separate boundaries."""
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    core_dockerfile = CORE_DOCKERFILE.read_text(encoding="utf-8")
    worker_dockerfile = WORKER_DOCKERFILE.read_text(encoding="utf-8")

    assert "core-service:" in compose
    assert "compute-worker:" in compose
    assert "target: runtime" in compose
    assert 'command: ["python", "-m", "compute_worker.job_runner"]' in compose
    assert "EXPOSE 8000" in core_dockerfile
    assert "USER worker" in worker_dockerfile
    assert "compute_worker.job_runner" in worker_dockerfile


def test_s5_e04_no_active_aws_or_amazon_template_assignments() -> None:
    """The active environment contract does not retain stale AWS settings."""
    values = _parse_env_template()
    active_cloud_keys = [key for key in values if key.startswith(("AWS_", "AMAZON_"))]
    assert active_cloud_keys == []
