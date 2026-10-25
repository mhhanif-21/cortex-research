"""Mixin sisi baca untuk adapter pipeline laporan v2 asyncpg."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import UUID

from contracts.api.v1.report_pipeline import (
    ReportArtifactRead,
    ReportFacets,
    ReportFacetFormat,
    ReportFormatItem,
    ReportFormats,
    ReportPipelineStatus,
)
from contracts.report_formats import (
    SUPPORTED_PIPELINE_VERSIONS,
    format_label,
    is_supported_pipeline_version,
)
from core_service.domain.report_library_reads import ReportLibraryReadMixin
from core_service.domain.report_pipeline_base import (
    get_max_attempts_per_day,
    ReportPipelineNotFoundError,
)
from core_service.domain.json_lists import string_list
from core_service.domain.report_pipeline_helpers import (
    public_failure_code,
    public_job_status,
    report_job_identity,
)


class ReportAsyncpgReadMixin(ReportLibraryReadMixin):
    """Serve job status, artifact reads, and keyset-paginated report listings."""

    async def get_status(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportPipelineStatus:
        """Mengambil status pipeline laporan berdasarkan id laporan."""
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)
        now = datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT j.job_id, j.job_type, j.business_key, j.status, j.error_reason, j.next_attempt_at,
                       j.updated_at, j.attempt_count, r.id AS report_id,
                       COALESCE(r.paper_id, p.id) AS paper_id, r.pipeline_version,
                       p.title AS paper_title, p.authors AS paper_authors,
                       (SELECT count(*) FROM job_attempts a
                        WHERE a.job_id = j.job_id
                          AND a.started_at >= $4
                          AND a.started_at < $5) AS attempts_today
                FROM job_queue j
                JOIN papers p ON p.id::text = split_part(j.business_key, ':', 3)
                  AND p.tenant_id = j.tenant_id AND p.user_id = j.user_id
                LEFT JOIN reports r ON r.job_id = j.job_id AND r.deleted_at IS NULL
                  AND r.tenant_id = j.tenant_id AND r.user_id = j.user_id
                  AND r.paper_id = p.id AND r.pipeline_version = split_part(j.business_key, ':', 2)
                WHERE j.job_id = $1 AND j.tenant_id = $2 AND j.user_id = $3
                """,
                report_id, tenant_uuid, user_uuid, day_start, day_end,
            )
        if row is None or (
            row["pipeline_version"] is not None
            and not is_supported_pipeline_version(str(row["pipeline_version"]))
        ):
            raise ReportPipelineNotFoundError("report generation job not found")
        paper_id, pipeline_version = report_job_identity(row)

        raw_status = str(row["status"])
        public_status = public_job_status(raw_status)
        attempts_today = int(row["attempts_today"] or 0)
        max_attempts_per_day = get_max_attempts_per_day()
        can_retry_now = (raw_status == "retryable" and attempts_today < max_attempts_per_day)

        return ReportPipelineStatus(
            job_id=row["job_id"],
            paper_id=paper_id,
            pipeline_version=pipeline_version,
            status=public_status,
            report_id=row["report_id"],
            failure_code=public_failure_code(row["error_reason"]),
            next_attempt_at=row["next_attempt_at"],
            attempts_today=attempts_today,
            max_attempts_per_day=max_attempts_per_day,
            can_retry_now=can_retry_now,
            error_reason=public_failure_code(row["error_reason"]),
            updated_at=row["updated_at"],
            paper_title=str(row["paper_title"]) if row["paper_title"] else None,
            paper_authors=string_list(row["paper_authors"]) if row["paper_authors"] else None,
        )

    async def get_report(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportArtifactRead:
        """Mengambil artefak laporan beserta statusnya dari database."""
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT r.id, r.paper_id, r.pipeline_version, r.content_markdown, r.generated_at,
                       a.rendered_html, a.rendered_html_hash, a.signal_json,
                       (SELECT rt.score FROM ratings rt
                        WHERE rt.report_id = r.id AND rt.tenant_id = $2 AND rt.user_id = $3) AS rating
                FROM reports r JOIN report_pipeline_artifacts a ON a.report_id = r.id
                WHERE r.id = $1 AND r.tenant_id = $2 AND r.user_id = $3
                  AND r.deleted_at IS NULL AND r.status = 'report_ready'
                """,
                report_id, UUID(tenant_id), UUID(user_id),
            )
        if row is None or not is_supported_pipeline_version(str(row["pipeline_version"])):
            raise ReportPipelineNotFoundError("report not found")
        signal = row["signal_json"]
        if isinstance(signal, str):
            signal = json.loads(signal)
        return ReportArtifactRead(
            report_id=row["id"], paper_id=row["paper_id"],
            pipeline_version=row["pipeline_version"],
            format_label=format_label(str(row["pipeline_version"])),
            markdown_content=row["content_markdown"],
            html_content=row["rendered_html"], rendered_html_hash=row["rendered_html_hash"],
            signal=signal if isinstance(signal, dict) else {}, rating=row["rating"],
            generated_at=row["generated_at"],
        )

    async def list_paper_formats(
        self, *, tenant_id: str, user_id: str, paper_id: UUID
    ) -> ReportFormats:
        """Mendaftar format report siap milik paper dalam scope pemanggil."""
        async with self._pool.acquire() as conn:
            paper = await conn.fetchval(
                """SELECT 1 FROM papers WHERE id=$1 AND tenant_id=$2 AND user_id=$3""",
                paper_id, UUID(tenant_id), UUID(user_id),
            )
            if paper is None:
                raise ReportPipelineNotFoundError("paper not found")
            rows = await conn.fetch(
                """
                SELECT r.id AS report_id, r.pipeline_version, r.generated_at
                FROM reports r
                JOIN papers p ON p.id = r.paper_id
                  AND p.tenant_id = r.tenant_id AND p.user_id = r.user_id
                JOIN report_pipeline_artifacts a ON a.report_id = r.id
                WHERE r.paper_id = $1 AND r.tenant_id = $2 AND r.user_id = $3
                  AND r.deleted_at IS NULL AND r.status = 'report_ready'
                  AND r.pipeline_version = ANY($4::text[])
                ORDER BY r.generated_at DESC, r.id
                """,
                paper_id, UUID(tenant_id), UUID(user_id), list(SUPPORTED_PIPELINE_VERSIONS),
            )
        return ReportFormats(
            items=[
                ReportFormatItem(
                    report_id=row["report_id"],
                    pipeline_version=row["pipeline_version"],
                    format_label=format_label(str(row["pipeline_version"])),
                    generated_at=row["generated_at"],
                )
                for row in rows
            ]
        )

    async def list_facets(self, *, tenant_id: str, user_id: str) -> ReportFacets:
        """Mendaftar seluruh kategori dan format nyata dalam pustaka pemanggil."""
        tenant_uuid, user_uuid = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            categories = await conn.fetch(
                """
                SELECT DISTINCT ct.tag_code
                FROM report_contribution_tags ct
                JOIN reports r ON r.id = ct.report_id
                  AND r.tenant_id = ct.tenant_id AND r.user_id = ct.user_id
                WHERE ct.tenant_id = $1 AND ct.user_id = $2
                  AND ct.dimension = 'category'
                  AND r.deleted_at IS NULL AND r.status = 'report_ready'
                  AND r.pipeline_version = ANY($3::text[])
                ORDER BY ct.tag_code
                """,
                tenant_uuid, user_uuid, list(SUPPORTED_PIPELINE_VERSIONS),
            )
            versions = await conn.fetch(
                """
                SELECT DISTINCT pipeline_version
                FROM reports
                WHERE tenant_id = $1 AND user_id = $2 AND deleted_at IS NULL
                  AND status = 'report_ready'
                  AND pipeline_version = ANY($3::text[])
                ORDER BY pipeline_version
                """,
                tenant_uuid, user_uuid, list(SUPPORTED_PIPELINE_VERSIONS),
            )
        return ReportFacets(
            categories=[str(row["tag_code"]) for row in categories],
            formats=[
                ReportFacetFormat(
                    pipeline_version=str(row["pipeline_version"]),
                    format_label=format_label(str(row["pipeline_version"])),
                )
                for row in versions
            ],
        )
