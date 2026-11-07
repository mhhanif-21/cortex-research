"""Pemeriksaan kesetaraan komposisi handler worker."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from compute_worker.app import get_job_router
from compute_worker.service.report_state_graph import RealReportJobHandler
from compute_worker.service.v2_report_handler import V2ReportJobHandler

PRODUCTION_JOB_TYPES = {
    "inactivity_autonomous_generation",
    "inactivity_summary",
    "daily_fetch",
    "rank_candidates",
    "daily_reminder",
    "translation_batch",
    "triage.proxy_interest_score",
    "personalization_model_training",
    "arxiv_daily_count",
    "report_generation_v2",
    "format_studio",
    "custom_format_report",
}
LOCAL_JOB_TYPES = PRODUCTION_JOB_TYPES | {"report_generation"}


def test_local_and_production_register_the_same_real_handlers(monkeypatch) -> None:
    """Memastikan kedua mode memakai daftar handler dan implementasi nyata yang setara."""

    routers = []
    for mode in ("local", "production"):
        monkeypatch.setenv("WORKER_RUNTIME_MODE", mode)
        routers.append(get_job_router(worker_id="worker-registration-test"))

    local_router, production_router = routers
    assert set(local_router._handlers) == LOCAL_JOB_TYPES
    assert set(production_router._handlers) == PRODUCTION_JOB_TYPES
    assert "report_generation" not in production_router._handlers
    shared_job_types = set(local_router._handlers) & set(production_router._handlers)
    assert {
        job_type: type(handler)
        for job_type, handler in local_router._handlers.items()
        if job_type in shared_job_types
    } == {
        job_type: type(handler)
        for job_type, handler in production_router._handlers.items()
    }
    assert isinstance(local_router._handlers["report_generation"], RealReportJobHandler)
    assert isinstance(production_router._handlers["report_generation_v2"], V2ReportJobHandler)
    assert local_router._handlers["inactivity_autonomous_generation"] is (
        local_router._handlers["inactivity_summary"]
    )
    assert production_router._handlers["daily_fetch"] is production_router._handlers[
        "rank_candidates"
    ]


@pytest.mark.asyncio
async def test_unregistered_job_type_is_rejected(monkeypatch) -> None:
    """Menolak job yang tidak tersedia pada daftar handler worker."""

    monkeypatch.setenv("WORKER_RUNTIME_MODE", "local")
    router = get_job_router()
    job = SimpleNamespace(type="unsupported_job")

    with pytest.raises(ValueError, match="unsupported_job"):
        await router.route_and_handle(job, context=None)
