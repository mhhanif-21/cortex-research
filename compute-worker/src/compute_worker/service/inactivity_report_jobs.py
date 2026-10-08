"""Penyisipan job laporan seleksi otonom dan resolusi format laporan default."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from contracts.report_formats import (
    PIPELINE_VERSION_SOURCE_READTHROUGH,
    SUPPORTED_PIPELINE_VERSIONS,
)
from compute_worker.domain.job import Job


async def resolve_default_pipeline_version(connection: Any, job: Job) -> str:
    """Membaca format laporan default pengguna untuk job seleksi otonom."""

    value = await connection.fetchval(
        "SELECT generation_config->>'default_pipeline_version' FROM user_settings "
        "WHERE tenant_id=$1 AND user_id=$2",
        job.tenant_id,
        job.user_id,
    )
    if not isinstance(value, str) or value not in SUPPORTED_PIPELINE_VERSIONS:
        return PIPELINE_VERSION_SOURCE_READTHROUGH
    return value


async def enqueue_report_job(
    connection: Any,
    job: Job,
    *,
    job_id: UUID,
    paper_id: UUID,
    pipeline_version: str,
    run_id: UUID,
) -> None:
    """Menyisipkan satu job report idempoten untuk paper yang dipilih."""

    await connection.execute(
        """INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,
                                  payload_ref,contract_version,status,priority,correlation_id)
           VALUES($1,$2,$3,'report_generation_v2',$4,$5,$6,'core.v1','queued',10,$7)
           ON CONFLICT(user_id,job_type,business_key,idempotency_key) DO NOTHING""",
        job_id, job.tenant_id, job.user_id,
        f"report:{pipeline_version}:{paper_id}", f"inactivity:{run_id}",
        f"postgres://inactivity-generation/{run_id}", job.correlation_id,
    )


__all__ = ["enqueue_report_job", "resolve_default_pipeline_version"]
