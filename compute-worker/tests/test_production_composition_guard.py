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


def test_production_composition_does_not_import_legacy_graph():
    """Proses Python baru menolak import closure legacy saat router production dibangun."""
    import subprocess
    import sys

    script = '''
import importlib.abc
import sys
blocked = {
    "compute_worker.service.report_state_graph",
    "compute_worker.service.report_checkpoint_control",
    "compute_worker.adapters.gemini_provider",
    "compute_worker.integration.filesystem_checkpoint_store",
}
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in blocked:
            raise AssertionError("legacy import in production: " + fullname)
sys.meta_path.insert(0, Guard())
from compute_worker.service.handler_registry import build_job_router
async def pool():
    return None
router = build_job_router(pool, worker_id="production-import-test", runtime_mode="production")
assert "report_generation_v2" in router._handlers
assert "report_generation" not in router._handlers
assert not blocked.intersection(sys.modules)
'''
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
