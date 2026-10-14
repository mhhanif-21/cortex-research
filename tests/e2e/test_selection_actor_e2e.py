"""Regresi asal keputusan dan kedaluwarsa daftar melalui API dan PostgreSQL nyata."""

from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from compute_worker.domain.inactivity_generation import (
    InactivitySelectionDecision,
    InactivitySelectionOutput,
)
from compute_worker.domain.job import Job, JobStatus
from compute_worker.service.inactivity_generation_repository import AsyncpgInactivityRepository
from compute_worker.service.inactivity_generation_support import InactivityGenerationStateError
from tests.e2e import seed


def _today() -> date:
    """Mengambil tanggal lokal yang digunakan jadwal pengguna uji."""
    return datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Jakarta")).date()


async def _prepare(harness, offer_date: date):
    """Menyiapkan sepuluh tawaran dan kuota tiga laporan tanpa mengubah fixture bersama."""
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool, tenant_id, user_id,
        generation_config={"min_reports": 3, "max_reports": 3},
    )
    identifiers = tuple(f"2601.{index:05d}" for index in range(1, 11))
    papers = await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, offer_date, identifiers,
    )
    now = datetime.now(timezone.utc)
    job = Job(
        job_id=uuid4(), tenant_id=tenant_id, user_id=user_id,
        job_type="inactivity_autonomous_generation", status=JobStatus.RUNNING,
        correlation_id=uuid4(), created_at=now, updated_at=now,
    )
    repository = AsyncpgInactivityRepository(harness.pool)
    return tenant_id, user_id, papers, job, repository


def _selection(candidates, selected_ids):
    """Membentuk keputusan terkendali untuk menguji publikasi snapshot yang tertunda."""
    return InactivitySelectionOutput(decisions=tuple(
        InactivitySelectionDecision(
            paper_id=candidate.paper_id,
            selected=candidate.paper_id in selected_ids,
            rationale="Controlled selection publication for concurrency regression",
        )
        for candidate in candidates
    ))


async def _confirm(harness, user_id, offer_date: date, paper_ids):
    """Mengirim konfirmasi manual melalui endpoint produksi dengan kunci unik."""
    return await harness.core.post(
        f"/v1/daily-lists/{offer_date.isoformat()}/generate",
        json={"paper_ids": [str(paper_id) for paper_id in paper_ids]},
        headers=harness.auth_headers(user_id, idempotency_key=f"actor-regression-{uuid4()}"),
    )


@pytest.mark.asyncio
async def test_manual_confirmation_invalidates_pending_automatic_selection(harness):
    """Konfirmasi pengguna membatalkan publikasi otomatis dari snapshot tawaran sebelumnya."""
    offer_date = _today()
    tenant_id, user_id, papers, job, repository = await _prepare(harness, offer_date)
    run_id, _, _ = await repository.begin(job, offer_date)
    _, _, candidates, minimum, maximum = await repository.load_context(job, offer_date)
    manual_ids = {paper_id for paper_id, _ in papers[:3]}
    automatic_ids = {paper_id for paper_id, _ in papers[3:6]}
    output = _selection(candidates, automatic_ids)

    # Snapshot otomatis dibaca dahulu, sedangkan konfirmasi manual selesai sebelum publikasi.
    response = await _confirm(harness, user_id, offer_date, manual_ids)
    assert response.status_code == 200, response.text
    decisions = await harness.pool.fetch(
        """SELECT p.decision, p.decision_actor, count(*) AS item_count
           FROM daily_list_items item JOIN daily_lists list ON list.id=item.daily_list_id
           JOIN papers p ON p.id=item.paper_id
           WHERE list.tenant_id=$1 AND list.user_id=$2 AND list.local_date=$3
           GROUP BY p.decision,p.decision_actor""",
        tenant_id, user_id, offer_date,
    )
    assert {(row["decision"], row["decision_actor"], row["item_count"]) for row in decisions} == {
        ("selected", "user", 3), ("rejected", "user", 7),
    }
    dashboard = await harness.core.get("/v1/dashboard/summary", headers=harness.auth_headers(user_id))
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["total"] == 10
    assert dashboard.json()["research_metrics"]["rejected_by_user"] == 7
    try:
        await repository.publish(
            run_id=run_id, job=job, local_date=offer_date, candidates=candidates,
            output=output, minimum=minimum, maximum=maximum,
        )
    except InactivityGenerationStateError:
        pass

    notifications = await harness.pool.fetchval(
        "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 "
        "AND event_type='inactivity_papers_selected'",
        tenant_id, user_id,
    )
    processing = await harness.pool.fetchval(
        "SELECT count(*) FROM papers WHERE tenant_id=$1 AND user_id=$2 AND status='processing'",
        tenant_id, user_id,
    )
    assert notifications == 0, "Automatic publication emitted an LLM notification after manual confirmation"
    assert processing == 3, "Automatic publication processed papers rejected by the user"


@pytest.mark.asyncio
async def test_completed_automatic_selection_blocks_later_manual_confirmation(harness):
    """Daftar yang telah diputuskan otomatis tidak menerima konfirmasi manual berikutnya."""
    offer_date = _today() - timedelta(days=2)
    tenant_id, user_id, papers, job, repository = await _prepare(harness, offer_date)
    run_id, _, _ = await repository.begin(job, offer_date)
    _, _, candidates, minimum, maximum = await repository.load_context(job, offer_date)
    await repository.publish(
        run_id=run_id, job=job, local_date=offer_date, candidates=candidates,
        output=_selection(candidates, {paper_id for paper_id, _ in papers[:3]}),
        minimum=minimum, maximum=maximum,
    )
    actor_counts = await harness.pool.fetch(
        """SELECT decision,decision_actor,count(*) AS item_count FROM papers
           WHERE tenant_id=$1 AND user_id=$2 GROUP BY decision,decision_actor""",
        tenant_id, user_id,
    )
    assert {(row["decision"], row["decision_actor"], row["item_count"]) for row in actor_counts} == {
        ("selected", "llm", 3), ("skipped", "llm", 7),
    }
    dashboard = await harness.core.get("/v1/dashboard/summary", headers=harness.auth_headers(user_id))
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["total"] == 10
    assert dashboard.json()["research_metrics"]["selected_by_llm"] == 3
    assert dashboard.json()["research_metrics"]["skipped_by_llm"] == 7
    response = await _confirm(harness, user_id, offer_date, [papers[3][0]])
    assert response.status_code == 409, "Manual confirmation changed a list already decided automatically"


@pytest.mark.asyncio
async def test_expired_daily_list_blocks_manual_report_generation(harness):
    """Daftar berumur lebih dari dua hari hanya dapat dibaca tanpa generasi manual baru."""
    offer_date = _today() - timedelta(days=2)
    _, user_id, papers, _, _ = await _prepare(harness, offer_date)
    response = await _confirm(harness, user_id, offer_date, [papers[0][0]])
    assert response.status_code == 409, "Expired daily list accepted a new manual selection"
