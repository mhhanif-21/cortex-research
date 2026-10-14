"""Memastikan peran runtime hanya membaca objek yang diberi hak pada schema Cortex."""

import asyncio
import os
from datetime import datetime, timezone
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
from core_service.infrastructure.daily_schedule_coordinator import sync_user_schedules
from core_service.infrastructure.database_settings import CORE_DATABASE_SERVER_SETTINGS


@pytest_asyncio.fixture
async def db_pool(run_migrations):
    """Menyediakan koneksi PostgreSQL migrasi untuk menguji hak peran runtime."""
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=1,
        server_settings=TEST_DATABASE_SERVER_SETTINGS,
    )
    try:
        yield pool
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_cortex_api_role_reads_cortex_and_cannot_read_public_relation(db_pool):
    """Peran API dapat membaca tabel aplikasi, tetapi gagal pada tabel tanpa grant."""
    relation_name = f"role_isolation_{uuid4().hex}"
    async with db_pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(f"CREATE TABLE public.{relation_name} (id integer)")
            await connection.execute(
                f"REVOKE ALL ON TABLE public.{relation_name} FROM PUBLIC, cortex_api"
            )
            await connection.execute("SET LOCAL ROLE cortex_api")
            identity = await connection.fetchrow(
                """SELECT current_user AS role_name, current_schema() AS schema_name,
                          to_regclass('memberships')::oid AS resolved_memberships,
                          to_regclass('cortex.memberships')::oid AS cortex_memberships,
                          current_setting('search_path') AS search_path"""
            )
            membership_count = await connection.fetchval("SELECT count(*) FROM memberships")
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                async with connection.transaction():
                    await connection.fetchval(f"SELECT count(*) FROM public.{relation_name}")

    assert identity["role_name"] == "cortex_api"
    assert identity["schema_name"] == "cortex"
    assert identity["resolved_memberships"] == identity["cortex_memberships"]
    assert identity["search_path"] == "cortex,pg_catalog,public,extensions"
    assert membership_count >= 0


@pytest.mark.asyncio
async def test_concurrent_schedule_sync_keeps_one_job_per_scoped_business_key(db_pool):
    """Dua sinkronisasi serentak mempertahankan ID dan kunci job jadwal yang sama."""
    tenant_id, user_id = uuid4(), uuid4()
    now_utc = datetime(2026, 10, 14, 0, 0, tzinfo=timezone.utc)
    await db_pool.execute(
        "INSERT INTO auth.users (id, email) VALUES ($1, $2)",
        user_id,
        f"{user_id}@example.test",
    )
    await db_pool.execute(
        """INSERT INTO user_settings (
               id, tenant_id, user_id, timezone, fetch_time, notification_time,
               reminder_time, generation_config, personalization_config
           ) VALUES ($1, $2, $3, 'Asia/Jakarta', '08:00', '09:00', '20:00', '{}', '{}')""",
        uuid4(), tenant_id, user_id,
    )
    runtime_pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=3,
        server_settings=CORE_DATABASE_SERVER_SETTINGS,
    )
    try:
        async def synchronize():
            """Menjalankan satu sinkronisasi dalam transaksi berperan API."""
            async with runtime_pool.acquire() as connection:
                async with connection.transaction():
                    await connection.execute("SET LOCAL ROLE cortex_api")
                    return await sync_user_schedules(
                        connection, tenant_id, user_id, now_utc=now_utc
                    )

        first_ids, second_ids = await asyncio.gather(synchronize(), synchronize())
        rows = await db_pool.fetch(
            """SELECT job_type, business_key, job_id FROM job_queue
               WHERE tenant_id=$1 AND user_id=$2""",
            tenant_id,
            user_id,
        )
    finally:
        await runtime_pool.close()

    assert first_ids == second_ids
    scoped_keys = [(row["job_type"], row["business_key"]) for row in rows]
    assert len(scoped_keys) == len(set(scoped_keys))
    assert {row["job_id"] for row in rows if row["job_type"] != "arxiv_daily_count"} == set(first_ids)
