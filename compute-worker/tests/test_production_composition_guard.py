"""Structural and configuration checks for the Worker F134 production root."""

from __future__ import annotations

from pathlib import Path

import pytest

from compute_worker.job_runner import validate_worker_runtime_configuration


def test_production_rejects_mock_provider_mode(monkeypatch) -> None:
    monkeypatch.setenv("WORKER_RUNTIME_MODE", "production")
    monkeypatch.setenv("WORKER_REPOSITORY_BINDING", "postgresql")
    monkeypatch.setenv("PROVIDER_MODE", "mock")

    with pytest.raises(RuntimeError, match="mock/fake/in-memory"):
        validate_worker_runtime_configuration()


def test_production_rejects_in_memory_repository(monkeypatch) -> None:
    monkeypatch.setenv("WORKER_RUNTIME_MODE", "production")
    monkeypatch.setenv("WORKER_REPOSITORY_BINDING", "inmemory-job-repository")
    monkeypatch.setenv("PROVIDER_MODE", "gemini")

    with pytest.raises(RuntimeError, match="mock/fake/in-memory"):
        validate_worker_runtime_configuration()


def test_production_requires_the_durable_daily_discovery_binding(monkeypatch) -> None:
    monkeypatch.setenv("WORKER_RUNTIME_MODE", "production")
    monkeypatch.setenv("WORKER_REPOSITORY_BINDING", "postgresql-job-queue")
    monkeypatch.setenv("PROVIDER_MODE", "gemini")

    monkeypatch.setenv("WORKER_ENABLED_CAPABILITIES", "daily-discovery")
    with pytest.raises(RuntimeError, match="asyncpg-job-queue-daily-discovery"):
        validate_worker_runtime_configuration()


def test_worker_production_entrypoint_calls_the_fail_closed_guard() -> None:
    root = Path(__file__).parents[1] / "src" / "compute_worker" / "job_runner.py"
    assert "validate_worker_runtime_configuration()" in root.read_text(encoding="utf-8")
