"""Verifikasi isolasi klaim worker dari tabel bayangan pada skema public."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest

from compute_worker.repository.database_pool import create_worker_pool
from compute_worker.repository.job_repository import WorkerJobRepository


_DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://postgres:postgres@cortex-test-db:5432/cortex",
)


@pytest.mark.asyncio
async def test_worker_claim_uses_cortex_queue_when_public_queue_is_shadowed(db_pool):
    """Pastikan queue public tetap queued ketika worker mengklaim queue cortex."""

    cortex_job_id = uuid.uuid4()
    public_job_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    async with db_pool.acquire() as connection:
        await connection.execute(
            "CREATE TABLE IF NOT EXISTS public.job_queue "
            "(LIKE cortex.job_queue INCLUDING DEFAULTS INCLUDING CONSTRAINTS)"
        )
        for schema_name, job_id in (
            ("cortex", cortex_job_id),
            ("public", public_job_id),
        ):
            await connection.execute(
                f"""
                INSERT INTO {schema_name}.job_queue
                    (job_id, tenant_id, user_id, job_type, business_key, status,
                     priority, created_at, updated_at, version, attempt_count)
                VALUES ($1, $2, $3, 'report_generation', NULL, 'queued', 0, $4, $4, 1, 0)
                """,
                job_id,
                tenant_id,
                user_id,
                now,
            )

    pool = await create_worker_pool(_DATABASE_URL)
    try:
        async with pool.acquire() as connection:
            search_path = await connection.fetchval("SHOW search_path")
            current_role = await connection.fetchval("SELECT current_user")
        assert [schema.strip() for schema in search_path.split(",")] == [
            "cortex",
            "pg_catalog",
            "public",
            "extensions",
        ]
        assert current_role == "cortex_worker"

        job = await WorkerJobRepository(pool).claim_next("namespace-worker", now)

        assert job is not None
        assert job.id == cortex_job_id
        async with db_pool.acquire() as connection:
            cortex_status = await connection.fetchval(
                "SELECT status::text FROM cortex.job_queue WHERE job_id = $1",
                cortex_job_id,
            )
            public_status = await connection.fetchval(
                "SELECT status::text FROM public.job_queue WHERE job_id = $1",
                public_job_id,
            )
        assert cortex_status == "running"
        assert public_status == "queued"
    finally:
        await pool.close()
        async with db_pool.acquire() as connection:
            await connection.execute(
                "DELETE FROM public.job_queue WHERE job_id = $1", public_job_id
            )
            await connection.execute(
                "DELETE FROM cortex.job_attempts WHERE job_id = $1", cortex_job_id
            )
            await connection.execute(
                "DELETE FROM cortex.job_queue WHERE job_id = $1", cortex_job_id
            )
