"""Regresi reuse session ONNX dan cancellation inferensi pada service produksi."""

import asyncio
import os
from threading import Event

import pytest

from compute_worker.service.personalization_scoring_onnx import _LoadedOnnxModel
from compute_worker.service.personalization_scoring_types import PersonalizationCandidate
from compute_worker.service.personalization_scoring_utils import _feature_contract
from support_database import create_test_pool
from test_personalization_reranking import _activate_model, _clean, _job, _onnx_payload, _scorer, _TestArtifactStorage


@pytest.mark.asyncio
async def test_concurrent_load_reuses_one_onnx_session():
    """Pemuatan bersamaan assignment sama memakai satu session dan keluaran inferensi setara."""
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    try:
        await _clean(pool)
        job, storage = _job(), _TestArtifactStorage()
        await _activate_model(pool, job=job, storage=storage, payload=_onnx_payload())
        scorer = _scorer(pool, storage)
        model = await scorer._repository.active_model(job)
        contract, reason = _feature_contract(model)
        assert reason is None
        loaded = await asyncio.gather(*(scorer._model_loader.load(model=model, contract=contract) for _ in range(3)))
        assert all(item is loaded[0] for item in loaded)
        assert storage.reads == 1
        vector = (0.0,) * contract.input_dimension
        assert loaded[0].infer([vector]) == loaded[1].infer([vector])
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_cancelled_inference_does_not_record_late_scores(monkeypatch):
    """Cancel saat thread ONNX aktif tidak menulis skor atau mengubah assignment sesudahnya."""
    pool = await create_test_pool(os.environ["DATABASE_URL"])
    started, release = Event(), Event()
    original = _LoadedOnnxModel.infer

    def blocked_infer(self, features):
        """Menahan boundary CPU lalu tetap menjalankan inferensi ONNX sesungguhnya."""
        started.set()
        release.wait(timeout=2)
        return original(self, features)

    monkeypatch.setattr(_LoadedOnnxModel, "infer", blocked_infer)
    task = None
    try:
        await _clean(pool)
        job, storage = _job(), _TestArtifactStorage()
        registry_id, _ = await _activate_model(pool, job=job, storage=storage, payload=_onnx_payload())
        task = asyncio.create_task(_scorer(pool, storage).score(
            job=job, candidates=[PersonalizationCandidate(candidate_id="cancelled", abstract_en="Original English abstract")],
            consumer="inactivity_pre_ranking",
        ))
        for _ in range(1000):
            if started.is_set():
                break
            await asyncio.sleep(0.001)
        assert started.is_set() and not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        release.set()
        await asyncio.sleep(0.02)
        assert await pool.fetchval("SELECT count(*) FROM score_explanations WHERE model_registry_id=$1", registry_id) == 0
        assert await pool.fetchval("SELECT active FROM model_assignments WHERE model_registry_id=$1", registry_id)
    finally:
        release.set()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await pool.close()
