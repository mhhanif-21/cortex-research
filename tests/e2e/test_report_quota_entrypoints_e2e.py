"""Regresi HTTP dan database untuk kuota bersama seluruh pintu submission laporan."""

import asyncio
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from contracts.daily_scheduling import resolve_user_timezone
from tests.e2e import seed


async def prepare(harness):
    """Membuat scope akun aktif dengan pengaturan zona waktu dan route nyata."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    await seed.seed_settings(harness.pool, tenant, user)
    await seed.seed_model_routes(harness.pool, tenant, user)
    return tenant, user


async def manual(harness, user, identifier, key):
    """Mengirim submission manual melalui API produksi."""
    return await harness.core.post(
        "/v1/papers/manual", json={"arxiv_input": identifier},
        headers=harness.auth_headers(user, idempotency_key=key),
    )


async def generate(harness, user, paper_id, key):
    """Mengirim submission general dengan kunci idempotensi eksplisit."""
    return await harness.core.post(
        "/v1/reports/generate", json={"paper_id": str(paper_id)},
        headers=harness.auth_headers(user, idempotency_key=key),
    )


@pytest.mark.asyncio
async def test_manual_general_retry_regenerate_and_explore_share_quota(harness, monkeypatch):
    """Pintu lain tidak dapat melewati penundaan kuota dan retry tidak menagih dua kali."""
    monkeypatch.setenv("REPORT_DAILY_QUOTA", "1")
    tenant, user = await prepare(harness)
    first = await manual(harness, user, "2601.51001", "quota-manual-first-0001")
    assert first.status_code == 202, first.text
    job_id = UUID(first.json()["job_id"])
    blocked = await manual(harness, user, "2601.51002", "quota-manual-defer-0001")
    assert blocked.json()["outcome"] == "deferred"
    bypass = await generate(harness, user, blocked.json()["paper_id"], "quota-general-bypass-0001")
    assert bypass.status_code == 429, bypass.text

    await harness.pool.execute("UPDATE job_queue SET status='retryable' WHERE job_id=$1", job_id)
    retry = await harness.core.post(f"/v1/reports/jobs/{job_id}/retry", headers=harness.auth_headers(user))
    assert retry.status_code == 200, retry.text
    await harness.pool.execute("UPDATE job_queue SET status='failed' WHERE job_id=$1", job_id)
    await harness.pool.execute("UPDATE papers SET status='report_failed' WHERE id=$1", UUID(first.json()["paper_id"]))
    manual_replay = await manual(harness, user, "2601.51001", "quota-manual-first-0001")
    assert manual_replay.json()["job_id"] == str(job_id) and manual_replay.json()["status"] == "failed"
    replay = await generate(harness, user, first.json()["paper_id"], "quota-manual-first-0001")
    assert replay.status_code == 202 and replay.json()["job_id"] == str(job_id)
    regenerate = await generate(harness, user, first.json()["paper_id"], "quota-explicit-new-0001")
    assert regenerate.status_code == 429, regenerate.text

    search = await harness.core.post("/v1/custom-search", json={"category_key": "ai", "max_results": 1}, headers=harness.auth_headers(user))
    assert search.status_code == 200, search.text
    body = search.json()
    explored = await harness.core.post(
        f"/v1/custom-search/{body['session_id']}/generate",
        json={"selected_candidate_ids": [body["candidates"][0]["candidate_id"]]},
        headers=harness.auth_headers(user, idempotency_key="quota-explore-block-0001"),
    )
    assert explored.status_code == 429, explored.text
    assert await harness.pool.fetchval("SELECT count(*) FROM report_admissions WHERE tenant_id=$1 AND user_id=$2", tenant, user) == 1


@pytest.mark.asyncio
async def test_general_race_and_account_isolation(harness, monkeypatch):
    """Dua HTTP submission bersamaan tidak melampaui cap dan tidak memakai unit akun lain."""
    monkeypatch.setenv("REPORT_DAILY_QUOTA", "1")
    tenant, user = await prepare(harness)
    today = datetime.now(timezone.utc).astimezone(resolve_user_timezone(None)).date()
    papers = await seed.seed_offered_papers(harness.pool, tenant, user, today, ("2601.52001", "2601.52002"))
    await harness.pool.execute("UPDATE papers SET status='accepted' WHERE tenant_id=$1 AND user_id=$2", tenant, user)
    responses = await asyncio.gather(*(generate(harness, user, paper[0], f"quota-http-race-{index:04d}") for index, paper in enumerate(papers)))
    assert sorted(response.status_code for response in responses) == [202, 429]
    other_tenant, other_user = await prepare(harness)
    other = await manual(harness, other_user, "2601.52003", "quota-other-account-0001")
    assert other.status_code == 202 and other.json()["job_id"]
    assert await harness.pool.fetchval("SELECT count(*) FROM report_admissions WHERE tenant_id=$1", other_tenant) == 1


@pytest.mark.asyncio
async def test_daily_batch_rolls_back_all_decisions_when_capacity_is_insufficient(harness, monkeypatch):
    """Kapasitas batch tidak cukup menggulung semua job, seleksi, exclusion, dan unit."""
    monkeypatch.setenv("REPORT_DAILY_QUOTA", "1")
    tenant, user = await prepare(harness)
    today = datetime.now(timezone.utc).astimezone(resolve_user_timezone(None)).date()
    papers = await seed.seed_offered_papers(harness.pool, tenant, user, today, ("2601.53001", "2601.53002"))
    response = await harness.core.post(
        f"/v1/daily-lists/{today.isoformat()}/generate", json={"paper_ids": [str(paper[0]) for paper in papers]},
        headers=harness.auth_headers(user, idempotency_key="quota-batch-rollback-0001"),
    )
    assert response.status_code == 429, response.text
    assert await harness.pool.fetchval("SELECT count(*) FROM report_admissions WHERE user_id=$1", user) == 0
    assert await harness.pool.fetchval("SELECT count(*) FROM exclusions WHERE user_id=$1", user) == 0
    assert await harness.pool.fetchval("SELECT count(*) FROM papers WHERE user_id=$1 AND status='processing'", user) == 0


@pytest.mark.asyncio
async def test_inactivity_publication_obeys_shared_capacity(harness, monkeypatch):
    """Publikasi inactivity tidak membuat pilihan atau job parsial saat kuota penuh."""
    from tests.e2e.test_selection_actor_e2e import _prepare, _selection, _today
    from persistence.report_admission import ReportQuotaExceeded
    from test_support.report_admission import seed_report_usage

    monkeypatch.setenv("REPORT_DAILY_QUOTA", "1")
    day = _today() - timedelta(days=2)
    tenant, user, papers, job, repository = await _prepare(harness, day)
    run_id, _, _ = await repository.begin(job, day)
    _, _, candidates, minimum, maximum = await repository.load_context(job, day)
    async with harness.pool.acquire() as conn:
        await seed_report_usage(conn, tenant, user, 1)
    with pytest.raises(ReportQuotaExceeded):
        await repository.publish(
            run_id=run_id, job=job, local_date=day, candidates=candidates,
            output=_selection(candidates, {paper[0] for paper in papers[:3]}), minimum=minimum, maximum=maximum,
        )
    assert await harness.pool.fetchval("SELECT count(*) FROM inactivity_generation_items WHERE run_id=$1", run_id) == 0
    assert await harness.pool.fetchval("SELECT finalized_at FROM daily_lists WHERE user_id=$1 AND local_date=$2", user, day) is None
