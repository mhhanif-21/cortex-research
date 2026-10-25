"""Pengujian PostgreSQL untuk reservasi laporan atomik lintas transaksi."""

import asyncio
import os
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from persistence.job_queue_enqueue import enqueue_job
from persistence.report_admission import ReportQuotaExceeded, reserve_report_job
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS


@pytest_asyncio.fixture
async def db_pool(run_migrations):
    """Menyediakan koneksi PostgreSQL setelah migrasi lengkap untuk satu skenario."""
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        yield pool
    finally:
        await pool.close()


async def submit(pool, tenant, user, key, *, rollback=False):
    """Menjalankan primitif enqueue produksi dalam transaksi sesungguhnya."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await enqueue_job(
                conn, tenant_id=tenant, user_id=user, job_type="report_generation_v2",
                business_key=key, idempotency_key=key, correlation_id=uuid4(), returning="status",
            )
            if rollback:
                raise RuntimeError("rollback requested")
            return row


@pytest.mark.asyncio
async def test_race_replay_and_scope_isolation(db_pool, monkeypatch):
    """Race tidak melewati cap, replay stabil, dan akun lain mempunyai kapasitas sendiri."""
    monkeypatch.setenv("REPORT_DAILY_QUOTA", "1")
    tenant, user = uuid4(), uuid4()
    result = await asyncio.gather(
        submit(db_pool, tenant, user, "race-a"), submit(db_pool, tenant, user, "race-b"),
        return_exceptions=True,
    )
    assert sum(isinstance(value, ReportQuotaExceeded) for value in result) == 1
    winner = next(value for value in result if not isinstance(value, Exception))
    key = await db_pool.fetchval("SELECT business_key FROM job_queue WHERE job_id=$1", winner["job_id"])
    assert (await submit(db_pool, tenant, user, key))["job_id"] == winner["job_id"]
    assert await db_pool.fetchval("SELECT count(*) FROM report_admissions WHERE tenant_id=$1", tenant) == 1
    assert (await submit(db_pool, tenant, uuid4(), "other-user"))["job_id"] != winner["job_id"]


@pytest.mark.asyncio
async def test_rollback_restores_capacity(db_pool, monkeypatch):
    """Kegagalan transaksi menggulung job dan unit kuota sekaligus."""
    monkeypatch.setenv("REPORT_DAILY_QUOTA", "1")
    tenant, user = uuid4(), uuid4()
    with pytest.raises(RuntimeError, match="rollback requested"):
        await submit(db_pool, tenant, user, "rolled-back", rollback=True)
    assert await db_pool.fetchval("SELECT count(*) FROM report_admissions WHERE user_id=$1", user) == 0
    assert (await submit(db_pool, tenant, user, "replacement"))["status"] == "queued"


@pytest.mark.asyncio
async def test_retry_reuses_unit_but_new_submission_consumes_unit(db_pool, monkeypatch):
    """Retry mempertahankan unit awal dan regenerate eksplisit tidak menjadi replay."""
    monkeypatch.setenv("REPORT_DAILY_QUOTA", "1")
    tenant, user = uuid4(), uuid4()
    original = await submit(db_pool, tenant, user, "original")
    async with db_pool.acquire() as conn:
        async with conn.transaction():
            await reserve_report_job(conn, tenant=tenant, user=user, job_id=original["job_id"])
    await db_pool.execute("UPDATE job_queue SET status='failed' WHERE job_id=$1", original["job_id"])
    with pytest.raises(ReportQuotaExceeded):
        await submit(db_pool, tenant, user, "regenerate")


@pytest.mark.asyncio
async def test_provider_usage_is_not_report_usage(db_pool, monkeypatch):
    """Ledger panggilan provider lama tidak ditafsirkan sebagai jumlah laporan."""
    monkeypatch.setenv("REPORT_DAILY_QUOTA", "1")
    tenant, user = uuid4(), uuid4()
    await db_pool.execute(
        """INSERT INTO quota_usage_log(id,tenant_id,user_id,capability,provider,period_start,units)
           VALUES($1,$2,$3,'report.write','gemini',CURRENT_DATE,100)""", uuid4(), tenant, user,
    )
    assert (await submit(db_pool, tenant, user, "first-report"))["status"] == "queued"


@pytest.mark.asyncio
async def test_admission_uses_account_day_and_service_rls(db_pool):
    """Ledger mengikuti zona akun dan tersedia hanya melalui policy layanan Cortex."""
    tenant, user = uuid4(), uuid4()
    await db_pool.execute(
        "INSERT INTO user_settings(id,tenant_id,user_id,timezone,fetch_time,notification_time) VALUES($1,$2,$3,'America/Los_Angeles','06:00','09:00')",
        uuid4(), tenant, user,
    )
    job = await submit(db_pool, tenant, user, "calendar")
    assert await db_pool.fetchval(
        "SELECT local_date=(created_at AT TIME ZONE 'America/Los_Angeles')::date FROM report_admissions WHERE job_id=$1",
        job["job_id"],
    )
    assert await db_pool.fetchval("SELECT relrowsecurity FROM pg_class WHERE oid='cortex.report_admissions'::regclass")
    assert await db_pool.fetchval("SELECT has_table_privilege('cortex_worker','cortex.report_admissions','INSERT')")


def test_report_quota_contract_matches_runtime_fields():
    """Kontrak executable mencatat 429, header generate, dan seluruh atribut status retry."""
    from pathlib import Path
    import yaml
    from contracts.api.v1.report_pipeline import ReportPipelineStatus

    spec = yaml.safe_load((Path(__file__).parents[2] / "contracts/openapi/core-v1.yaml").read_text())
    for path in ("/v1/reports/generate", "/v1/reports/jobs/{job_id}/retry", "/v1/daily-lists/{local_date}/generate", "/v1/custom-search/{session_id}/generate"):
        assert "429" in spec["paths"][path]["post"]["responses"]
    schema = spec["components"]["schemas"]["ReportPipelineStatus"]
    assert set(schema["properties"]) == set(ReportPipelineStatus.model_fields)
    assert set(schema["required"]) == {name for name, field in ReportPipelineStatus.model_fields.items() if field.is_required()}
    assert spec["components"]["parameters"]["RequiredXIdempotencyKey"]["name"] == "X-Idempotency-Key"
