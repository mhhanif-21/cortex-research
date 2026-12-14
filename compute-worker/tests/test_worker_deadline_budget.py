"""Regresi deadline produksi dan kapasitas blocking saat timeout atau cancel."""

import asyncio
from datetime import datetime, timedelta, timezone
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from compute_worker.domain.job import JobOutcome
from compute_worker.domain.router import JobContext
from compute_worker.service import attempt_budget
from compute_worker.service.bounded_execution import run_blocking
from compute_worker.service.lease_manager import LeaseManager
from compute_worker.service.v2_report_execution import V2ReportExecutionService


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["source", "prepare", "graph", "publication"])
async def test_slow_stage_uses_one_attempt_deadline(monkeypatch, stage):
    """Setiap tahap lambat dibatalkan tanpa publikasi terlambat atau reset deadline."""
    monkeypatch.setattr(attempt_budget, "FINALIZATION_SECONDS", 0)
    events = []

    async def boundary(name, value):
        """Menggantung port eksternal terpilih sampai deadline membatalkannya."""
        events.append(name)
        if stage == name:
            await asyncio.Event().wait()
        return value

    class Loader:
        """Port sumber untuk pengujian deadline service produksi."""
        async def load(self, job):
            """Mengembalikan identitas sumber atau menunggu batas akuisisi."""
            return await boundary("source", (SimpleNamespace(source_hash="sha256:source"), {}))

    class Provider:
        """Port provider yang merekam pelepasan resource saat prepare dibatalkan."""
        async def prepare_job(self, job):
            """Menunggu prepare bila skenario memerlukan timeout provider."""
            await boundary("prepare", None)
        def release_job(self, job):
            """Merekam pelepasan snapshot provider setelah timeout atau sukses."""
            events.append("release")

    class Graph:
        """Port graph yang mengembalikan hasil hanya sebelum deadline."""
        _provider = Provider()
        async def execute(self, **kwargs):
            """Menghasilkan outcome sukses tanpa memalsukan logika publikasi produksi."""
            return await boundary("graph", SimpleNamespace(status="SUCCEEDED"))

    class Writer:
        """Port publikasi untuk membuktikan tidak ada hasil setelah cancellation."""
        async def persist_result(self, *args, **kwargs):
            """Menandai commit hanya bila publikasi selesai sebelum deadline."""
            await boundary("publication", None)
            events.append("committed")
            return JobOutcome.SUCCEEDED

    job = SimpleNamespace(id=uuid4(), tenant_id=uuid4(), user_id=uuid4(), business_key=f"report:html_single_paper_v2:{uuid4()}")
    context = JobContext(worker_id="deadline", correlation_id=uuid4(), deadline=datetime.now(timezone.utc) + timedelta(seconds=0.05))
    result = await V2ReportExecutionService(source_loader=Loader(), graph=Graph(), artifact_writer=Writer()).handle(job, context)
    assert result.outcome == JobOutcome.RETRYABLE
    assert result.failure_code == "DEADLINE_EXCEEDED"
    assert "committed" not in events
    if stage != "source":
        assert "release" in events


def test_invocation_configuration_covers_attempt_and_shutdown(monkeypatch):
    """Konfigurasi invocation terlalu pendek ditolak sebelum worker mengklaim job."""
    monkeypatch.setenv("REPORT_ATTEMPT_TIMEOUT_MINUTES", "30")
    monkeypatch.setenv("WORKER_INVOCATION_TIMEOUT_SECONDS", "1800")
    with pytest.raises(ValueError, match="shutdown reserve"):
        attempt_budget.invocation_seconds()
    monkeypatch.setenv("WORKER_INVOCATION_TIMEOUT_SECONDS", "2100")
    assert attempt_budget.invocation_seconds() == 2100


@pytest.mark.asyncio
async def test_invocation_near_end_does_not_claim():
    """Worker dengan sisa waktu pendek tidak mengambil job tambahan."""
    repository = SimpleNamespace(reclaim_expired=AsyncMock(return_value=0), claim_next=AsyncMock())
    manager = LeaseManager(repository, None, "owner", invocation_deadline=datetime.now(timezone.utc) + timedelta(seconds=10))
    assert await manager.execute_bounded_loop() == 0
    repository.claim_next.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancelled_blocking_call_keeps_capacity_until_thread_finishes():
    """Cancel pemanggil tidak menambah kapasitas dan event loop tetap responsif."""
    release = Event()
    started = Event()

    def block():
        """Menahan satu thread hingga skenario melepaskannya secara eksplisit."""
        started.set()
        release.wait(timeout=2)

    tasks = [asyncio.create_task(run_blocking(block)) for _ in range(2)]
    try:
        for _ in range(100):
            if started.is_set():
                break
            await asyncio.sleep(0.001)
        await asyncio.sleep(0.01)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        next_call = asyncio.create_task(run_blocking(lambda: "available"))
        await asyncio.sleep(0.02)
        assert not next_call.done()
        release.set()
        assert await asyncio.wait_for(next_call, 1) == "available"
    finally:
        release.set()


@pytest.mark.asyncio
async def test_cancelled_worker_records_retryable_completion():
    """Shutdown membatalkan handler lalu menutup attempt dengan fencing repository."""
    started = asyncio.Event()
    job = SimpleNamespace(
        id=uuid4(), type="report_generation", lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=30), correlation_id=uuid4()
    )

    async def route(*args):
        """Menahan handler sampai shutdown membatalkan task invocation."""
        started.set()
        await asyncio.Event().wait()

    repository = SimpleNamespace(reclaim_expired=AsyncMock(return_value=0), claim_next=AsyncMock(return_value=job), complete_atomically=AsyncMock(return_value=True))
    router = SimpleNamespace(route_and_handle=route)
    task = asyncio.create_task(LeaseManager(repository, router, "owner").execute_bounded_loop())
    await asyncio.wait_for(started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    repository.complete_atomically.assert_awaited_once_with(job, JobOutcome.RETRYABLE, "WORKER_CANCELLED")


@pytest.mark.asyncio
@pytest.mark.parametrize("committed", [False, True])
async def test_cancelled_upload_cleans_only_assets_without_committed_manifest(committed):
    """Kompensasi saat cancel menjaga aset committed dan membersihkan upload yang belum terpakai."""
    from compute_worker.service.v2_report_persistence import V2ArtifactWriter

    started = asyncio.Event()
    asset = SimpleNamespace(object_key="attempt-scoped-asset")
    job = SimpleNamespace(id=uuid4(), tenant_id=uuid4(), user_id=uuid4())
    publication = SimpleNamespace(job_id=job.id, tenant_id=job.tenant_id, user_id=job.user_id, validate=lambda: None, private_assets=lambda: (asset,))
    repository = SimpleNamespace(uncommitted_assets=AsyncMock(return_value=() if committed else (asset,)), persist_success=AsyncMock())

    async def upload(assets):
        """Menggantung batas Storage agar task dibatalkan saat request upload aktif."""
        started.set()
        await asyncio.Event().wait()

    storage = SimpleNamespace(put_assets=upload, delete_assets=AsyncMock())
    task = asyncio.create_task(V2ArtifactWriter(repository, "owner", asset_store=storage).persist_result(publication, job))
    await asyncio.wait_for(started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    repository.uncommitted_assets.assert_awaited_once_with((asset,))
    if committed:
        storage.delete_assets.assert_not_awaited()
    else:
        storage.delete_assets.assert_awaited_once_with((asset,))
    repository.persist_success.assert_not_awaited()
