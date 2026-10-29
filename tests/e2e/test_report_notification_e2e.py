"""E2E notifikasi laporan: sukses manual, seleksi otonom LLM, dan gagal terminal."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


async def _submit_manual(harness, user_id, arxiv_input: str, key: str):
    """Mengirim satu paper manual arXiv melalui batas HTTP Core."""

    return await harness.core.post(
        "/v1/papers/manual",
        json={"arxiv_input": arxiv_input, "withdrawn_confirmation": False},
        headers=harness.auth_headers(user_id, idempotency_key=key),
    )


async def _inbox_items(harness, user_id) -> list[dict]:
    """Membaca seluruh item inbox pengguna dari endpoint notifikasi kanonik."""

    response = await harness.core.get(
        "/v1/notifications?page_size=50", headers=harness.auth_headers(user_id)
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def _enqueue_inactivity(harness, tenant_id, user_id, offer_date: date) -> None:
    """Menjadwalkan job seleksi otonom yang menargetkan tanggal penawaran diberikan."""

    # Business key memuat tanggal eksekusi (H+1); service memulihkan tanggal penawaran.
    scheduled = (offer_date + timedelta(days=1)).isoformat()
    await seed.enqueue_job(
        harness.pool,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="inactivity_autonomous_generation",
        business_key=f"inactivity_autonomous_generation:{scheduled}",
        payload_ref=f"postgres://inactivity_autonomous_generation/{scheduled}",
    )


@pytest.mark.asyncio
async def test_manual_generation_persists_report_complete_notification(harness):
    """Laporan sukses menghasilkan event report_complete dengan deep link report."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)

    submit = await _submit_manual(harness, user_id, "2601.00001", "e2e-report-notif-complete")
    assert submit.status_code == 202, submit.text
    paper_id = UUID(submit.json()["paper_id"])

    processed = await harness.drain()
    assert processed >= 1

    async with harness.pool.acquire() as conn:
        paper = await conn.fetchrow(
            "SELECT title, arxiv_id, status::text AS status FROM papers WHERE id=$1", paper_id
        )
        report_id = await conn.fetchval(
            "SELECT id FROM reports WHERE paper_id=$1 AND status='report_ready'", paper_id
        )

    assert paper["status"] == "report_ready"
    assert report_id is not None

    notifications = await _inbox_items(harness, user_id)
    complete = [item for item in notifications if item["event_type"] == "report_complete"]
    assert len(complete) == 1
    notification = complete[0]
    assert notification["title"] == "Laporan selesai"
    assert paper["title"] in notification["body"]
    assert paper["arxiv_id"] in notification["body"]
    assert notification["deep_link"] == f"/reports/{report_id}"
    assert notification["correlation_id"] is not None


@pytest.mark.asyncio
async def test_inactivity_selection_notification_exposes_all_llm_titles_via_inbox(harness):
    """Seleksi otonom empat paper menyajikan seluruh judul terpilih melalui endpoint inbox."""

    tenant_id, user_id = seed.new_scope()
    offer_date = _today()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool,
        tenant_id,
        user_id,
        generation_config={"min_reports": 1, "max_reports": 4},
    )
    await seed.seed_offered_papers(
        harness.pool,
        tenant_id,
        user_id,
        offer_date,
        ("2601.00001", "2601.00002", "2601.00003", "2601.00004"),
    )
    await harness.pool.execute(
        """UPDATE daily_lists SET available_at=now()-interval '25 hours',
                  expires_at=now()-interval '1 hour'
           WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3""",
        tenant_id, user_id, offer_date,
    )
    harness.inactivity_selector.select_count = 4

    await _enqueue_inactivity(harness, tenant_id, user_id, offer_date)
    processed = await harness.drain()
    assert processed >= 1

    async with harness.pool.acquire() as conn:
        titles = [
            row["title"]
            for row in await conn.fetch(
                "SELECT title FROM papers WHERE tenant_id=$1 AND user_id=$2 ORDER BY arxiv_id",
                tenant_id,
                user_id,
            )
        ]
        selected = await conn.fetchval(
            "SELECT count(*) FROM inactivity_generation_items "
            "WHERE tenant_id=$1 AND user_id=$2 AND selected=true",
            tenant_id,
            user_id,
        )

    assert selected == 4
    assert len(titles) == 4

    notifications = await _inbox_items(harness, user_id)
    llm_items = [
        item for item in notifications if item["event_type"] == "inactivity_papers_selected"
    ]
    assert len(llm_items) == 1
    notification = llm_items[0]

    # Body merangkum keputusan; seluruh judul disajikan melalui payload inbox.
    assert notification["title"] == "Automatic paper selection completed"
    assert "Selected 4 papers for reports" in notification["body"]
    assert "skipped 0" in notification["body"]
    assert notification["skipped_paper_titles"] == []
    assert offer_date.isoformat() in notification["body"]
    assert notification["deep_link"] == f"/daily-lists/{offer_date.isoformat()}"
    assert sorted(notification["paper_titles"]) == sorted(titles)


@pytest.mark.asyncio
async def test_terminal_report_failure_persists_report_failed_notification(harness):
    """Kegagalan terminal route model menghasilkan event report_failed dengan payload benar."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    # Route model sengaja tidak disemai: resolver nyata menolak job dengan
    # RuntimeError yang mengandung "model route", sehingga handler
    # mengklasifikasikannya terminal MODEL_ROUTE_INVALID. Jalur provider
    # fail_all tidak dipakai karena kegagalan provider tetap retryable pada
    # allowlist terminal v2_report_execution dan normalisasi queue ke failed
    # tidak memanggil notifier setelah commit. Jalur V2ReportAlreadyCommittedError
    # juga tidak dapat dipicu jujur lewat HTTP karena Core menolak job duplikat
    # untuk report yang sudah committed.
    submit = await _submit_manual(harness, user_id, "2601.00002", "e2e-report-notif-failed")
    assert submit.status_code == 202, submit.text
    paper_id = UUID(submit.json()["paper_id"])
    job_id = UUID(submit.json()["job_id"])

    processed = await harness.drain()
    assert processed >= 1

    async with harness.pool.acquire() as conn:
        job = await conn.fetchrow(
            "SELECT status::text AS status, error_reason FROM job_queue WHERE job_id=$1", job_id
        )
        paper = await conn.fetchrow(
            "SELECT title, arxiv_id, status::text AS status FROM papers WHERE id=$1", paper_id
        )

    assert job["status"] == "failed"
    assert job["error_reason"] == "MODEL_ROUTE_INVALID"
    assert paper["status"] == "report_failed"

    notifications = await _inbox_items(harness, user_id)
    failed = [item for item in notifications if item["event_type"] == "report_failed"]
    assert len(failed) == 1
    notification = failed[0]
    assert notification["title"] == "Pembuatan laporan gagal"
    assert paper["title"] in notification["body"]
    assert paper["arxiv_id"] in notification["body"]
    assert notification["deep_link"] == f"/papers/{paper['arxiv_id']}"
    assert notification["correlation_id"] is not None
