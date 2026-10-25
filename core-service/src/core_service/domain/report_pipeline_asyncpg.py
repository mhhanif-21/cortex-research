"""Adapter Supabase/PostgreSQL untuk permukaan kirim dan baca laporan Core v2."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from persistence.report_admission import lock_report_account, reserve_report_job

from contracts.api.v1.report_pipeline import ReportGenerationSubmission, ReportPipelineStatus
from core_service.domain.report_pipeline_asyncpg_reads import ReportAsyncpgReadMixin
from core_service.domain.report_pipeline_base import (
    PrivateAssetGateway,
    ReportPipelineConflictError,
    ReportPipelineNotFoundError,
    ReportPipelineRepository,
    V2_REPORT_JOB_TYPE,
    get_max_attempts_per_day,
    report_business_key,
)
from core_service.domain.job_queue_enqueue import enqueue_job
from core_service.domain.report_pipeline_helpers import public_job_status, report_job_identity
from core_service.domain.report_format_settings import resolve_pipeline_version


class AsyncpgReportPipelineRepository(ReportAsyncpgReadMixin, ReportPipelineRepository):
    """Supabase/PostgreSQL adapter for Core's v2 submission/read surface."""

    def __init__(self, pool, asset_gateway: PrivateAssetGateway | None = None) -> None:
        """Mengikat pool, asset_gateway untuk operasi AsyncpgReportPipelineRepository."""
        self._pool = pool
        self._asset_gateway = asset_gateway

    async def submit(
        self,
        *,
        tenant_id: str,
        user_id: str,
        paper_id: UUID,
        pipeline_version: str | None,
        idempotency_key: str,
        correlation_id: UUID,
    ) -> ReportGenerationSubmission:
        """Mengirim permintaan laporan baru ke pipeline asyncpg."""
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await lock_report_account(conn, tenant_uuid, user_uuid)
                pipeline_version = await resolve_pipeline_version(
                    conn, tenant_uuid, user_uuid, pipeline_version
                )
                business_key = report_business_key(pipeline_version, paper_id)
                paper = await conn.fetchrow(
                    """
                    SELECT id, status
                    FROM papers
                    WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                    FOR UPDATE
                    """,
                    paper_id, tenant_uuid, user_uuid,
                )
                if paper is None:
                    raise ReportPipelineNotFoundError("paper not found")

                existing = await conn.fetchrow(
                    """
                    SELECT job_id, status
                    FROM job_queue
                    WHERE user_id = $1 AND job_type = $2
                      AND business_key = $3 AND idempotency_key = $4
                    """,
                    user_uuid, V2_REPORT_JOB_TYPE, business_key, idempotency_key,
                )
                if existing is not None:
                    return ReportGenerationSubmission(
                        job_id=existing["job_id"], paper_id=paper_id,
                        pipeline_version=pipeline_version,
                        status=public_job_status(str(existing["status"])),
                        idempotency_key=idempotency_key,
                    )

                # Satu paper hanya boleh memiliki satu job report aktif; kunci
                # idempotensi klien yang berbeda tetap memetakan ke job aktif itu.
                active = await conn.fetchrow(
                    """
                    SELECT job_id, status
                    FROM job_queue
                    WHERE user_id = $1 AND job_type = $2
                      AND business_key = $3
                      AND status IN ('queued', 'running', 'retryable')
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    user_uuid, V2_REPORT_JOB_TYPE, business_key,
                )
                if active is not None:
                    return ReportGenerationSubmission(
                        job_id=active["job_id"], paper_id=paper_id,
                        pipeline_version=pipeline_version,
                        status=public_job_status(str(active["status"])),
                        idempotency_key=idempotency_key,
                    )

                paper_status = str(paper["status"])
                if paper_status == "processing":
                    raise ReportPipelineConflictError("paper report generation is already in progress")
                committed = await conn.fetchval(
                    """
                    SELECT 1 FROM reports
                    WHERE paper_id = $1 AND tenant_id = $2 AND user_id = $3
                      AND pipeline_version = $4 AND deleted_at IS NULL
                    """,
                    paper_id, tenant_uuid, user_uuid, pipeline_version,
                )
                if committed:
                    raise ReportPipelineConflictError(
                        "paper already has a committed report for this format"
                    )
                if paper_status not in {"accepted", "deferred", "report_failed", "report_ready"}:
                    raise ReportPipelineConflictError(
                        f"paper status {paper_status} is not eligible for report generation"
                    )

                await conn.execute(
                    """
                    UPDATE papers
                    SET status = 'processing', updated_at = now(), version = version + 1
                    WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                    """,
                    paper_id, tenant_uuid, user_uuid,
                )

                row = await enqueue_job(
                    conn,
                    tenant_id=tenant_uuid,
                    user_id=user_uuid,
                    job_type="report_generation_v2",
                    business_key=business_key,
                    idempotency_key=idempotency_key,
                    contract_version="2.0",
                    correlation_id=correlation_id,
                    conflict="touch",
                    returning="status",
                )
        return ReportGenerationSubmission(
            job_id=row["job_id"], paper_id=paper_id, pipeline_version=pipeline_version,
            status=public_job_status(str(row["status"])), idempotency_key=idempotency_key,
        )

    async def retry_job(
        self, *, tenant_id: str, user_id: str, job_id: UUID, correlation_id: UUID | None = None
    ) -> ReportPipelineStatus:
        """Mencoba ulang job laporan yang gagal pada pipeline asyncpg."""
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)
        now = datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await lock_report_account(conn, tenant_uuid, user_uuid)
                job = await conn.fetchrow(
                    """
                    SELECT job_id, job_type, business_key, status, error_reason
                    FROM job_queue
                    WHERE job_id = $1 AND tenant_id = $2 AND user_id = $3
                    FOR UPDATE
                    """,
                    job_id, tenant_uuid, user_uuid,
                )
                if job is None:
                    raise ReportPipelineNotFoundError("job not found")

                paper_id, _pipeline_version = report_job_identity(job)
                if not await conn.fetchval(
                    "SELECT 1 FROM papers WHERE id=$1 AND tenant_id=$2 AND user_id=$3",
                    paper_id, tenant_uuid, user_uuid,
                ):
                    raise ReportPipelineNotFoundError("report generation job not found")

                if str(job["status"]) != "retryable":
                    raise ReportPipelineConflictError(f"job with status '{job['status']}' cannot be retried now")
                await reserve_report_job(conn, tenant=tenant_uuid, user=user_uuid, job_id=job_id)

                attempts_today = await conn.fetchval(
                    """
                    SELECT count(*) FROM job_attempts
                    WHERE job_id = $1 AND started_at >= $2 AND started_at < $3
                    """,
                    job_id, day_start, day_end,
                )
                max_attempts = get_max_attempts_per_day()
                if int(attempts_today or 0) >= max_attempts:
                    raise ReportPipelineConflictError("maximum attempts per day reached for this job")

                await conn.execute(
                    """
                    UPDATE job_queue
                    SET status = 'queued',
                        next_attempt_at = now(),
                        updated_at = now(),
                        version = version + 1
                    WHERE job_id = $1
                    """,
                    job_id,
                )
                await conn.execute(
                    """
                    INSERT INTO job_events (id, job_id, event_type, payload, correlation_id, created_at, updated_at)
                    VALUES ($1, $2, 'job_manual_retry', '{"action": "retry_now"}'::jsonb, $3, now(), now())
                    """,
                    uuid4(), job_id, correlation_id,
                )
        return await self.get_status(tenant_id=tenant_id, user_id=user_id, report_id=job_id)

    async def delete_report(self, *, tenant_id: str, user_id: str, report_id: UUID) -> None:
        """Tombstone a report then delete only its unreferenced private objects."""
        tenant, user = UUID(tenant_id), UUID(user_id)
        object_keys: tuple[str, ...] = ()
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                found = await conn.fetchval("SELECT EXISTS(SELECT 1 FROM reports WHERE id=$1 AND tenant_id=$2 AND user_id=$3 FOR UPDATE)", report_id, tenant, user)
                if not found:
                    raise ReportPipelineNotFoundError("report not found")
                rows = await conn.fetch(
                    "SELECT object_key FROM report_private_assets WHERE report_id=$1 AND tenant_id=$2 AND user_id=$3 AND purged_at IS NULL",
                    report_id, tenant, user,
                )
                object_keys = tuple(str(row["object_key"]) for row in rows)
                active = await conn.fetchval("SELECT deleted_at IS NULL FROM reports WHERE id=$1", report_id)
                if active:
                    for table in ("ratings", "report_contribution_tags", "compressed_signals", "report_signals", "report_pipeline_artifacts"):
                        await conn.execute(f"DELETE FROM {table} WHERE report_id=$1", report_id)
                    await conn.execute("UPDATE reports SET deleted_at=now(), updated_at=now(), version=version+1 WHERE id=$1 AND tenant_id=$2 AND user_id=$3", report_id, tenant, user)
                    await conn.execute("UPDATE report_private_assets SET deleted_at=COALESCE(deleted_at, now()) WHERE report_id=$1 AND tenant_id=$2 AND user_id=$3", report_id, tenant, user)
        await self._reconcile_object_keys(tenant, user, report_id, object_keys)

    async def get_asset_redirect(
        self, *, tenant_id: str, user_id: str, report_id: UUID, asset_id: UUID
    ) -> str:
        """Sign only an active asset belonging to the caller's report scope."""

        if self._asset_gateway is None:
            raise ReportPipelineNotFoundError("report asset not found")
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT a.object_key FROM report_private_assets a
                JOIN reports r ON r.id = a.report_id
                WHERE a.id=$1 AND a.report_id=$2 AND a.tenant_id=$3 AND a.user_id=$4
                  AND a.deleted_at IS NULL AND a.purged_at IS NULL AND r.deleted_at IS NULL
                """,
                asset_id, report_id, UUID(tenant_id), UUID(user_id),
            )
        if row is None:
            raise ReportPipelineNotFoundError("report asset not found")
        return await self._asset_gateway.signed_read_url(str(row["object_key"]))

    async def reconcile_deleted_assets(self, *, limit: int = 100) -> int:
        """Retry object cleanup while preserving tombstones when Storage is unavailable."""

        if self._asset_gateway is None:
            return 0
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT report_id, tenant_id, user_id, object_key FROM report_private_assets WHERE deleted_at IS NOT NULL AND purged_at IS NULL ORDER BY deleted_at LIMIT $1",
                limit,
            )
        reconciled = 0
        for row in rows:
            if await self._reconcile_object_keys(
                row["tenant_id"], row["user_id"], row["report_id"], (str(row["object_key"]),)
            ):
                reconciled += 1
        return reconciled

    async def _reconcile_object_keys(
        self, tenant: UUID, user: UUID, report_id: UUID, object_keys: tuple[str, ...]
    ) -> bool:
        """Merekonsiliasi kunci objek privat yang perlu dibersihkan setelah penghapusan laporan."""
        if not object_keys or self._asset_gateway is None:
            return False
        try:
            await self._asset_gateway.delete_objects(object_keys)
        except Exception:
            return False
        async with self._pool.acquire() as conn:
            await conn.execute(
                "UPDATE report_private_assets SET purged_at=now() WHERE report_id=$1 AND tenant_id=$2 AND user_id=$3 AND object_key = ANY($4::text[]) AND deleted_at IS NOT NULL",
                report_id, tenant, user, list(object_keys),
            )
        return True

    async def rate_report(self, *, tenant_id: str, user_id: str, report_id: UUID, score: int) -> int:
        """Upsert the sole rating row; a repeated score is idempotent."""
        if not 1 <= score <= 10:
            raise ValueError("rating must be between 1 and 10")
        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                found = await conn.fetchval("SELECT EXISTS(SELECT 1 FROM reports WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND deleted_at IS NULL)", report_id, tenant, user)
                if not found:
                    raise ReportPipelineNotFoundError("report not found")
                row = await conn.fetchrow("INSERT INTO ratings(id,tenant_id,user_id,report_id,score) VALUES($1,$2,$3,$4,$5) ON CONFLICT (user_id,report_id) DO UPDATE SET score=EXCLUDED.score,updated_at=now(),version=ratings.version+1 RETURNING score", uuid4(), tenant, user, report_id, score)
                return int(row["score"])
