"""Memverifikasi primitif antrean bersama terhadap PostgreSQL nyata."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from core_service.domain.job_queue_enqueue import enqueue_job
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS


@pytest_asyncio.fixture
async def db_pool(run_migrations):
    """Menyediakan pool PostgreSQL setelah seluruh migrasi diterapkan."""

    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        yield pool
    finally:
        await pool.close()


async def enqueue(pool, **overrides):
    """Membuat job uji dengan business key unik dan nilai bawaan produksi."""

    values = {
        "tenant_id": uuid4(),
        "user_id": uuid4(),
        "job_type": "shared_enqueue_test",
        "business_key": str(uuid4()),
        "correlation_id": uuid4(),
    }
    values.update(overrides)
    await enqueue_job(pool, **values)
    return values


@pytest.mark.asyncio
async def test_duplicate_business_key_keeps_single_original_job(db_pool):
    """Memastikan conflict nothing mempertahankan satu baris awal."""

    values = await enqueue(db_pool, priority=3)
    await enqueue(db_pool, **{**values, "priority": 9, "job_id": uuid4()})

    rows = await db_pool.fetch(
        "SELECT job_id, priority FROM job_queue WHERE user_id=$1 AND business_key=$2",
        values["user_id"],
        values["business_key"],
    )
    assert len(rows) == 1
    assert rows[0]["priority"] == 3


@pytest.mark.asyncio
async def test_reschedule_updates_queued_time_and_optional_priority(db_pool):
    """Memastikan reschedule queued memperbarui jadwal dan prioritas opsional."""

    due_at = datetime.now(timezone.utc) + timedelta(hours=2)
    values = await enqueue(db_pool, priority=1, next_attempt_at=due_at)
    next_due = due_at + timedelta(hours=1)
    await enqueue(
        db_pool,
        **{
            **values,
            "priority": 8,
            "next_attempt_at": next_due,
            "conflict": "reschedule",
            "update_priority": True,
        },
    )

    row = await db_pool.fetchrow(
        "SELECT priority, next_attempt_at, version FROM job_queue WHERE user_id=$1 AND business_key=$2",
        values["user_id"],
        values["business_key"],
    )
    assert row["priority"] == 8
    assert row["next_attempt_at"] == next_due
    assert row["version"] == 2


@pytest.mark.asyncio
async def test_reschedule_leaves_running_job_unchanged(db_pool):
    """Memastikan reschedule tidak mengubah job yang telah berjalan."""

    values = await enqueue(db_pool, priority=2)
    await db_pool.execute(
        "UPDATE job_queue SET status='running', next_attempt_at=$2, updated_at=$2 WHERE user_id=$1",
        values["user_id"],
        datetime(2020, 1, 1, tzinfo=timezone.utc),
    )
    before = await db_pool.fetchrow(
        "SELECT status, priority, next_attempt_at, updated_at, version FROM job_queue WHERE user_id=$1",
        values["user_id"],
    )

    await enqueue(
        db_pool,
        **{
            **values,
            "priority": 7,
            "next_attempt_at": datetime.now(timezone.utc),
            "conflict": "reschedule",
            "update_priority": True,
        },
    )

    after = await db_pool.fetchrow(
        "SELECT status, priority, next_attempt_at, updated_at, version FROM job_queue WHERE user_id=$1",
        values["user_id"],
    )
    assert dict(after) == dict(before)


@pytest.mark.asyncio
async def test_returning_modes_provide_requested_job_data(db_pool):
    """Memastikan RETURNING job_id dan status mengembalikan kolom yang diminta."""

    values = {
        "tenant_id": uuid4(),
        "user_id": uuid4(),
        "job_type": "shared_enqueue_returning_test",
        "business_key": str(uuid4()),
        "correlation_id": uuid4(),
    }
    job_id = uuid4()
    row = await enqueue_job(db_pool, **values, job_id=job_id, returning="job_id")
    assert row["job_id"] == job_id

    status_values = {**values, "business_key": str(uuid4())}
    status_job_id = uuid4()
    status_row = await enqueue_job(
        db_pool,
        **status_values,
        job_id=status_job_id,
        returning="status",
    )
    assert status_row["job_id"] == status_job_id
    assert status_row["status"] == "queued"


@pytest.mark.asyncio
async def test_reschedule_preserves_priority_unless_requested(db_pool):
    """Memastikan reschedule menjaga prioritas ketika opsi pembaruan mati."""

    values = await enqueue(db_pool, priority=4)
    await enqueue(
        db_pool,
        **{
            **values,
            "priority": 10,
            "next_attempt_at": datetime.now(timezone.utc),
            "conflict": "reschedule",
        },
    )
    priority = await db_pool.fetchval(
        "SELECT priority FROM job_queue WHERE user_id=$1 AND business_key=$2",
        values["user_id"],
        values["business_key"],
    )
    assert priority == 4


@pytest.mark.asyncio
async def test_touch_modes_keep_and_refresh_updated_at(db_pool):
    """Memastikan touch mempertahankan waktu dan touch_now memperbaruinya."""

    values = await enqueue(db_pool)
    old_time = datetime(2020, 1, 1, tzinfo=timezone.utc)
    await db_pool.execute(
        "UPDATE job_queue SET updated_at=$2 WHERE user_id=$1",
        values["user_id"],
        old_time,
    )
    await enqueue(db_pool, **{**values, "conflict": "touch"})
    assert await db_pool.fetchval(
        "SELECT updated_at FROM job_queue WHERE user_id=$1",
        values["user_id"],
    ) == old_time

    await enqueue(db_pool, **{**values, "conflict": "touch_now"})
    refreshed = await db_pool.fetchval(
        "SELECT updated_at FROM job_queue WHERE user_id=$1",
        values["user_id"],
    )
    assert refreshed > old_time


@pytest.mark.asyncio
async def test_enqueue_obeys_caller_transaction_rollback(db_pool):
    """Memastikan insert ikut rollback pada transaksi pemanggil."""

    values = {
        "tenant_id": uuid4(),
        "user_id": uuid4(),
        "job_type": "shared_enqueue_transaction_test",
        "business_key": str(uuid4()),
        "correlation_id": uuid4(),
    }
    async with db_pool.acquire() as connection:
        transaction = connection.transaction()
        await transaction.start()
        await enqueue_job(connection, **values)
        await transaction.rollback()

    count = await db_pool.fetchval(
        "SELECT count(*) FROM job_queue WHERE user_id=$1 AND business_key=$2",
        values["user_id"],
        values["business_key"],
    )
    assert count == 0
