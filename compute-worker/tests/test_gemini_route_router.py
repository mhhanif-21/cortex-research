"""deterministic fallback, snapshot, and redacted-ledger tests."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from contracts.api.v1.model_routes import (
    GEMINI_MODEL_IDS,
    MODEL_ROUTE_KEYS,
)
from compute_worker.domain.job import Job, JobStatus
from compute_worker.service.gemini_route_router import (
    GeminiRouteRouter,
    ModelRouteSnapshot,
    REPORT_STAGE_ROUTE_KEYS,
)
from compute_worker.service.gemini_stage_fallback import GeminiStageResponse, ProviderRequestBudget


def _job() -> Job:
    now = datetime.now(timezone.utc)
    return Job(
        job_id=uuid4(), tenant_id=uuid4(), user_id=uuid4(), job_type="report_generation_v2",
        status=JobStatus.RUNNING, correlation_id=uuid4(), created_at=now, updated_at=now,
    )


class _Resolver:
    def __init__(self, snapshots):
        self.snapshots = snapshots

    async def snapshot_for(self, tenant_id, user_id):
        return self.snapshots


class _Ledger:
    def __init__(self):
        self.records = []

    async def record_attempts(self, **kwargs):
        self.records.append(kwargs)


@pytest.mark.asyncio
async def test_route_snapshot_uses_only_typed_fallback_and_records_redacted_attempts() -> None:
    job = _job()
    snapshots = tuple(
        ModelRouteSnapshot(key, tuple(reversed(GEMINI_MODEL_IDS)) if key == "report.write" else GEMINI_MODEL_IDS, 7)
        for key in MODEL_ROUTE_KEYS
    )
    seen_models = []

    async def transport(model, payload, timeout):
        seen_models.append(model)
        if len(seen_models) == 1:
            return GeminiStageResponse(status_code=429)
        return GeminiStageResponse(status_code=200, body='{"ok": true}')

    ledger = _Ledger()
    router = GeminiRouteRouter(
        resolver=_Resolver(snapshots), ledger=ledger, transport=transport, api_key="test-key",
        live_approved=True, budget=ProviderRequestBudget(4),
    )
    await router.prepare_job(job)
    result = await router.invoke(
        stage="3_write", request_payload={"trusted_prompt": {}, "untrusted_input": {}}, validator=lambda value: value,
    )

    assert result.effective_model == "gemini-3.6-flash"
    assert seen_models == ["gemini-3.7-flash", "gemini-3.6-flash"]
    assert router.budget.used == 2
    assert ledger.records[0]["snapshot"].version == 7
    assert len(ledger.records[0]["attempts"]) == 2
    assert not hasattr(ledger.records[0]["attempts"][0], "prompt")
    router.release_job(job)


def test_all_twelve_route_keys_are_registered_and_only_report_stages_are_adapted() -> None:
    assert set(REPORT_STAGE_ROUTE_KEYS.values()) == {
        "report.content_plan", "report.structure_plan", "report.write",
        "report.evaluate", "report.repair", "report.signal",
    }
    assert len(MODEL_ROUTE_KEYS) == 12


def test_worker_production_route_composition_has_no_test_double_binding() -> None:
    root = Path(__file__).parents[1] / "src" / "compute_worker" / "service"
    handler = (root / "v2_report_handler.py").read_text(encoding="utf-8")
    router = (root / "gemini_route_router.py").read_text(encoding="utf-8")
    assert "build_gemini_route_router(" in handler
    assert "GeminiRouteRouter(" in router
    assert "AsyncpgModelRouteResolver(" in router
    assert not any(marker in handler + router for marker in ("Fake", "Mock", "InMemory"))


@pytest.mark.asyncio
async def test_cancelled_route_records_actual_attempt_before_releasing_job():
    """Ledger cancellation memakai snapshot akun yang tepat dan tidak mengirim fallback."""
    import asyncio

    job = _job()
    ledger = _Ledger()
    calls = []

    async def transport(model, payload, timeout):
        """Memicu cancellation pada batas jaringan provider pertama."""
        calls.append(model)
        raise asyncio.CancelledError()

    router = GeminiRouteRouter(
        resolver=_Resolver(tuple(ModelRouteSnapshot(key, GEMINI_MODEL_IDS, 7) for key in MODEL_ROUTE_KEYS)),
        ledger=ledger, transport=transport, api_key="test-key",
        live_approved=True, budget=ProviderRequestBudget(4),
    )
    await router.prepare_job(job)
    with pytest.raises(asyncio.CancelledError):
        await router.invoke(stage="3_write", request_payload={}, validator=lambda value: value)
    assert len(calls) == router.budget.used == 1
    assert ledger.records[0]["job"] == job
    assert ledger.records[0]["attempts"][0].failure_kind == "cancelled"
    router.release_job(job)
    assert not router._jobs and not router._job_snapshots and not router._budgets


@pytest.mark.asyncio
async def test_cancellation_ledger_timeout_preserves_cancellation(monkeypatch):
    """Ledger yang macet tidak menahan cancellation atau memicu panggilan provider baru."""
    import asyncio
    from unittest.mock import AsyncMock
    from types import SimpleNamespace
    import compute_worker.service.gemini_route_router as route_module

    monkeypatch.setattr(route_module, "CANCELLATION_LEDGER_TIMEOUT_SECONDS", 0.01)
    job = _job()

    async def cancelled_transport(*args):
        """Membatalkan request provider yang sudah dihitung pada budget."""
        raise asyncio.CancelledError()

    async def blocked_ledger(**kwargs):
        """Menggantikan I/O database yang berhenti merespons saat cancellation."""
        await asyncio.Event().wait()

    router = GeminiRouteRouter(
        resolver=_Resolver(tuple(ModelRouteSnapshot(key, GEMINI_MODEL_IDS, 7) for key in MODEL_ROUTE_KEYS)),
        ledger=SimpleNamespace(record_attempts=blocked_ledger),
        transport=AsyncMock(side_effect=cancelled_transport), api_key="test-key",
        live_approved=True, budget=ProviderRequestBudget(4),
    )
    await router.prepare_job(job)
    with pytest.raises(asyncio.CancelledError):
        await router.invoke(stage="3_write", request_payload={}, validator=lambda value: value)
    assert router.budget.used == router._transport.await_count == 1
    router.release_job(job)
