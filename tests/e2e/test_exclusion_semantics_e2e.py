"""E2E semantik exclusion: Tolak, laporan sukses, sisa batch, dan re-offer otonom."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from compute_worker.domain.job import Job, JobStatus
from compute_worker.service.inactivity_generation_repository import (
    AsyncpgInactivityRepository,
)

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")


def _today() -> date:
    """Mengembalikan tanggal lokal Asia/Jakarta agar selaras dengan jadwal harian."""

    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


def _build_job(tenant_id: UUID, user_id: UUID) -> Job:
    """Membangun Job valid untuk pemanggilan load_context tanpa antrean."""

    now = datetime.now(timezone.utc)
    return Job(
        job_id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="inactivity_autonomous_generation",
        status=JobStatus.QUEUED,
        created_at=now,
        updated_at=now,
    )


def _triage_headers(harness, user_id: UUID, key: str) -> dict[str, str]:
    """Menyusun header triase wajib Idempotency-Key dan X-Correlation-ID."""

    headers = harness.auth_headers(user_id, correlation_id=uuid4())
    headers["Idempotency-Key"] = key
    return headers


async def _triage(harness, user_id: UUID, paper_id: UUID, action: str, score: int | None, key: str):
    """Memanggil endpoint triase dengan payload aksi dan skor minat opsional."""

    payload: dict[str, object] = {"action": action}
    if score is not None:
        payload["interest_score"] = score
    return await harness.core.post(
        f"/v1/papers/{paper_id}/triage",
        json=payload,
        headers=_triage_headers(harness, user_id, key),
    )


async def _prepare_scope(harness, *, training_help: bool = True):
    """Menyiapkan scope pengguna beserta pengaturan latih manual."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool,
        tenant_id,
        user_id,
        personalization_config={"training_help": training_help},
    )
    return tenant_id, user_id


async def _prepare_papers(harness, arxiv_ids=("2601.00001", "2601.00002")):
    """Menyiapkan scope dan daftar harian berisi paper offered untuk triase."""

    tenant_id, user_id = await _prepare_scope(harness)
    pairs = await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, _today(), arxiv_ids
    )
    return tenant_id, user_id, pairs


async def _expire_offer_window(harness, tenant_id: UUID, user_id: UUID, offer_date: date) -> None:
    """Menyimpan deadline terlampaui pada daftar khusus skenario otonom."""
    expired_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await harness.pool.execute(
        "UPDATE daily_lists SET available_at=$4,expires_at=$5 WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
        tenant_id, user_id, offer_date, expired_at - timedelta(hours=24), expired_at,
    )


@pytest.mark.asyncio
async def test_reject_triage_creates_user_rejected_exclusion(harness):
    """Tolak manual menulis exclusion permanen beralasan user_rejected."""

    tenant_id, user_id, pairs = await _prepare_papers(harness)
    paper_id, item_id = pairs[0]

    response = await _triage(
        harness, user_id, paper_id, "reject", 2, "exclusion-reject-0001"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["score_source"] == "manual"
    assert body["interest_score"] == 2

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval(
            "SELECT status::text FROM papers WHERE id=$1", paper_id
        )
        exclusion = await conn.fetchrow(
            "SELECT reason FROM exclusions WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3",
            tenant_id,
            user_id,
            paper_id,
        )
        item_state = await conn.fetchval(
            "SELECT triage_state FROM daily_list_items WHERE id=$1", item_id
        )

    assert paper_status == "rejected"
    assert exclusion is not None and exclusion["reason"] == "user_rejected"
    assert item_state == "rejected"


@pytest.mark.asyncio
async def test_successful_manual_report_creates_report_generated_exclusion(harness):
    """Laporan sukses untuk paper accepted menulis exclusion report_generated."""

    tenant_id, user_id = await _prepare_scope(harness, training_help=False)
    paper_ids = await seed.seed_papers(
        harness.pool, tenant_id, user_id, ("2601.90001",), status="accepted"
    )
    paper_id = paper_ids[0]

    submit = await harness.core.post(
        "/v1/papers/manual",
        json={"arxiv_input": "2601.90001", "withdrawn_confirmation": False},
        headers=harness.auth_headers(user_id, idempotency_key="exclusion-report-0001"),
    )
    assert submit.status_code == 202, submit.text
    body = submit.json()
    assert body["outcome"] == "queued"
    assert UUID(body["paper_id"]) == paper_id

    processed = await harness.drain()
    assert processed >= 1

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval(
            "SELECT status::text FROM papers WHERE id=$1", paper_id
        )
        exclusion = await conn.fetchrow(
            "SELECT reason FROM exclusions WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3",
            tenant_id,
            user_id,
            paper_id,
        )
        reports = await conn.fetchval(
            "SELECT count(*) FROM reports WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3",
            tenant_id,
            user_id,
            paper_id,
        )

    assert paper_status == "report_ready"
    assert reports == 1
    assert exclusion is not None and exclusion["reason"] == "report_generated"


@pytest.mark.asyncio
async def test_batch_generate_excludes_unselected_daily_papers(harness):
    """Generate batch mengecualikan paper yang tidak dipilih dengan alasan unselected_daily."""

    tenant_id, user_id, pairs = await _prepare_papers(
        harness, ("2601.00001", "2601.00002", "2601.00003")
    )
    selected_ids = [str(pairs[0][0]), str(pairs[1][0])]

    response = await harness.core.post(
        f"/v1/daily-lists/{_today().isoformat()}/generate",
        json={"paper_ids": selected_ids},
        headers=harness.auth_headers(user_id, idempotency_key="exclusion-batch-0001"),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["generated_count"] == 2
    assert body["skipped_count"] == 1

    async with harness.pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT paper_id, reason FROM exclusions WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    assert len(rows) == 1
    assert rows[0]["paper_id"] == pairs[2][0]
    assert rows[0]["reason"] == "unselected_daily"


@pytest.mark.asyncio
async def test_unselected_llm_paper_remains_reofferable(harness):
    """Paper yang tidak dipilih LLM tetap offered tanpa exclusion dan kembali menjadi kandidat."""

    tenant_id, user_id, pairs = await _prepare_papers(harness)
    offer_date = _today()
    await _expire_offer_window(harness, tenant_id, user_id, offer_date)
    harness.inactivity_selector.select_count = 1
    scheduled = (offer_date + timedelta(days=1)).isoformat()

    await seed.enqueue_job(
        harness.pool,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="inactivity_autonomous_generation",
        business_key=f"inactivity_autonomous_generation:{scheduled}",
        payload_ref=f"postgres://inactivity_autonomous_generation/{scheduled}",
    )
    await harness.drain()

    selected_paper_id, _ = pairs[0]
    remaining_paper_id, remaining_item_id = pairs[1]

    async with harness.pool.acquire() as conn:
        selected_count = await conn.fetchval(
            "SELECT count(*) FROM inactivity_generation_items WHERE tenant_id=$1 AND user_id=$2 AND selected=true",
            tenant_id,
            user_id,
        )
        remaining_status = await conn.fetchval(
            "SELECT status::text FROM papers WHERE id=$1", remaining_paper_id
        )
        remaining_item_state = await conn.fetchval(
            "SELECT triage_state FROM daily_list_items WHERE id=$1", remaining_item_id
        )
        remaining_exclusions = await conn.fetchval(
            "SELECT count(*) FROM exclusions WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3",
            tenant_id,
            user_id,
            remaining_paper_id,
        )

    assert selected_count == 1
    assert remaining_status == "offered"
    assert remaining_item_state == "skipped"
    assert remaining_exclusions == 0

    repository = AsyncpgInactivityRepository(harness.pool)
    _, _, candidates, _, _ = await repository.load_context(
        _build_job(tenant_id, user_id), offer_date + timedelta(days=1)
    )
    candidate_ids = {candidate.paper_id for candidate in candidates}

    assert remaining_paper_id in candidate_ids
    assert selected_paper_id not in candidate_ids


@pytest.mark.asyncio
async def test_defer_triage_creates_no_exclusion_row(harness):
    """Tunda tidak menulis baris exclusion permanen apa pun untuk paper itu."""

    tenant_id, user_id, pairs = await _prepare_papers(harness)
    paper_id, _ = pairs[0]

    response = await _triage(
        harness, user_id, paper_id, "defer", 5, "exclusion-defer-0001"
    )
    assert response.status_code == 200, response.text

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval(
            "SELECT status::text FROM papers WHERE id=$1", paper_id
        )
        exclusions = await conn.fetchval(
            "SELECT count(*) FROM exclusions WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3",
            tenant_id,
            user_id,
            paper_id,
        )

    assert paper_status == "deferred"
    assert exclusions == 0
