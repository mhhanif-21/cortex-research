"""Penyisipan job laporan seleksi otonom dan resolusi format laporan default."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from contracts.report_formats import (
    PIPELINE_VERSION_SOURCE_READTHROUGH,
    SUPPORTED_PIPELINE_VERSIONS,
)
from compute_worker.domain.job import Job
from persistence.report_format_selection import ResolvedReportFormat, enqueue_selected_report, resolve_report_format


async def resolve_default_pipeline_version(connection: Any, job: Job) -> ResolvedReportFormat:
    """Membaca format laporan default pengguna untuk job seleksi otonom."""

    return await resolve_report_format(connection, job.tenant_id, job.user_id)



async def enqueue_report_job(
    connection: Any,
    job: Job,
    *,
    job_id: UUID,
    paper_id: UUID,
    pipeline_version: str | ResolvedReportFormat,
    run_id: UUID,
) -> None:
    """Menyisipkan satu job report idempoten untuk paper yang dipilih."""

    selection = pipeline_version if isinstance(pipeline_version, ResolvedReportFormat) else ResolvedReportFormat(pipeline_version)
    await enqueue_selected_report(
        connection, selection=selection, paper_id=paper_id,
        tenant_id=job.tenant_id,
        user_id=job.user_id,
        job_type="report_generation_v2",
        business_key=selection.business_key(paper_id),
        idempotency_key=f"inactivity:{run_id}",
        payload_ref=f"postgres://inactivity-generation/{run_id}",
        priority=10,
        correlation_id=job.correlation_id,
        job_id=job_id,
        conflict="nothing",
    )


__all__ = ["enqueue_report_job", "resolve_default_pipeline_version"]
