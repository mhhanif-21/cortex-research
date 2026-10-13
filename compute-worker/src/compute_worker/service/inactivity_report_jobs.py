"""Penyisipan job laporan seleksi otonom dan resolusi format laporan default."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from contracts.report_formats import (
    PIPELINE_VERSION_SOURCE_READTHROUGH,
    SUPPORTED_PIPELINE_VERSIONS,
)
from compute_worker.domain.job import Job
from compute_worker.repository.job_enqueue import enqueue_job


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

    await enqueue_job(
        connection,
        tenant_id=job.tenant_id,
        user_id=job.user_id,
        job_type="report_generation_v2",
        business_key=f"report:{pipeline_version}:{paper_id}",
        idempotency_key=f"inactivity:{run_id}",
        payload_ref=f"postgres://inactivity-generation/{run_id}",
        priority=10,
        correlation_id=job.correlation_id,
        job_id=job_id,
        conflict="nothing",
    )


__all__ = ["enqueue_report_job", "resolve_default_pipeline_version"]
