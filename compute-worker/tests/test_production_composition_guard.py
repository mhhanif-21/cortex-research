"""Structural and configuration checks for the Worker production root."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

import compute_worker.app as worker_app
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


@pytest.mark.asyncio
async def test_application_reuses_one_pool_and_clears_it_on_shutdown(monkeypatch) -> None:
    """Memastikan aplikasi memakai satu pool dan tidak menyimpan pool tertutup."""

    class Pool:
        """Pool terpantau untuk memeriksa satu kali penutupan resource."""

        def __init__(self) -> None:
            """Mencatat jumlah penutupan pool pada skenario pengujian."""

            self.close_calls = 0

        async def close(self) -> None:
            """Merekam permintaan penutupan pool dari lifespan aplikasi."""

            self.close_calls += 1

    pool = Pool()
    create_calls = 0

    async def create_pool(*args, **kwargs):
        """Mengembalikan pool terpantau sambil memberi ruang untuk konkurensi."""

        nonlocal create_calls
        create_calls += 1
        await asyncio.sleep(0)
        return pool

    monkeypatch.setattr(worker_app, "create_worker_pool", create_pool)
    monkeypatch.setattr(worker_app, "_db_pool", None)
    monkeypatch.setenv("DATABASE_URL", "postgresql://worker-test")

    first_pool, second_pool = await asyncio.gather(
        worker_app.get_db_pool(),
        worker_app.get_db_pool(),
    )
    assert first_pool is second_pool is pool
    assert create_calls == 1

    async with worker_app.lifespan(worker_app.app):
        pass

    assert pool.close_calls == 1
    assert worker_app._db_pool is None
