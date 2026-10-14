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
    ReportListItem,
    ReportPage,
    ReportPipelineStatus,
)
from contracts.report_formats import (
    SUPPORTED_PIPELINE_VERSIONS,
    format_label,
    is_supported_pipeline_version,
    pipeline_version_from_business_key,
)
from core_service.domain.report_cursor import decode_report_cursor, encode_report_cursor
from core_service.domain.report_pipeline_base import (
    get_max_attempts_per_day,
    ReportPipelineNotFoundError,
)
from core_service.domain.json_lists import string_list
from core_service.domain.report_pipeline_helpers import (
    public_failure_code,
    public_job_status,
)


class ReportAsyncpgReadMixin:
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
                SELECT j.job_id, j.business_key, j.status, j.error_reason, j.next_attempt_at,
                       j.updated_at, j.attempt_count, r.id AS report_id,
                       COALESCE(r.paper_id, p.id) AS paper_id, r.pipeline_version,
                       p.title AS paper_title, p.authors AS paper_authors,
                       (SELECT count(*) FROM job_attempts a
                        WHERE a.job_id = j.job_id
                          AND a.started_at >= $4
                          AND a.started_at < $5) AS attempts_today
                FROM job_queue j
                LEFT JOIN reports r ON r.job_id = j.job_id AND r.deleted_at IS NULL
                LEFT JOIN papers p ON (r.paper_id IS NOT NULL AND p.id = r.paper_id)
                WHERE j.job_id = $1 AND j.tenant_id = $2 AND j.user_id = $3
                """,
                report_id, tenant_uuid, user_uuid, day_start, day_end,
            )
        if row is None or (
            row["pipeline_version"] is not None
            and not is_supported_pipeline_version(str(row["pipeline_version"]))
        ):
            raise ReportPipelineNotFoundError("report generation job not found")
        paper_id = row["paper_id"]
        if paper_id is None:
            try:
                paper_id = UUID(str(row["business_key"]).rsplit(":", 1)[-1])
            except (AttributeError, ValueError) as exc:
                raise ReportPipelineNotFoundError("report generation job is invalid") from exc
        pipeline_version = row["pipeline_version"] or pipeline_version_from_business_key(
            str(row["business_key"])
        )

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
            error_reason=row["error_reason"],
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

    async def list_reports(
        self, *, tenant_id: str, user_id: str, cursor: str | None, page_size: int,
        keyword: str | None = None, contribution_type: str | None = None, min_rating: int | None = None,
        category: str | None = None, relevance_tag: str | None = None, status: str | None = None,
        generated_from: datetime | None = None,
        generated_to: datetime | None = None,
        pipeline_version: str | None = None,
    ) -> ReportPage:
        """Mendaftar laporan pengguna dengan filter dan paginasi."""
        cursor_value = decode_report_cursor(cursor)
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)
        report_status = status or "report_ready"

        query = """
            SELECT r.id, r.paper_id, r.status, r.pipeline_version, r.content_markdown,
                   r.generated_at, r.version,
                   p.title, COALESCE(p.authors, '[]'::jsonb) AS authors,
                   COALESCE((
                       SELECT array_agg(ct.tag_code ORDER BY ct.tag_code)
                       FROM report_contribution_tags ct
                       WHERE ct.report_id = r.id AND ct.dimension = 'category'
                   ), ARRAY[]::text[]) AS categories,
                   COALESCE((
                       SELECT array_agg(ct.tag_code ORDER BY ct.tag_code)
                       FROM report_contribution_tags ct
                       WHERE ct.report_id = r.id AND ct.dimension = 'relevance'
                   ), ARRAY[]::text[]) AS relevance_tags,
                   COALESCE((
                       SELECT array_agg(ct.tag_code ORDER BY ct.tag_code)
                       FROM report_contribution_tags ct
                       WHERE ct.report_id = r.id AND ct.dimension = 'contribution_type'
                   ), ARRAY[]::text[]) AS contribution_types,
                   (SELECT rt.score FROM ratings rt WHERE rt.report_id = r.id AND rt.user_id = $2) AS rating,
                   COALESCE(
                       array_agg(rs.id ORDER BY rs.created_at)
                       FILTER (WHERE rs.id IS NOT NULL),
                       ARRAY[]::uuid[]
                   ) AS signal_refs
            FROM reports r
            JOIN papers p ON p.id = r.paper_id AND p.tenant_id = r.tenant_id AND p.user_id = r.user_id
            JOIN report_pipeline_artifacts a ON a.report_id = r.id
            LEFT JOIN report_signals rs ON rs.report_id = r.id
            WHERE r.tenant_id = $1 AND r.user_id = $2
              AND r.deleted_at IS NULL
              AND r.status = $3
              AND r.pipeline_version = ANY($4::text[])
              AND r.content_markdown IS NOT NULL
        """
        args: list[object] = [
            tenant_uuid, user_uuid, report_status, list(SUPPORTED_PIPELINE_VERSIONS)
        ]
        if keyword:
            # Kata kunci menjangkau judul paper maupun isi laporan yang sudah tersimpan.
            query += f" AND (p.title ILIKE ${len(args)+1} OR r.content_markdown ILIKE ${len(args)+1})\n"
            args.append(f"%{keyword.strip()}%")
        if contribution_type:
            query += f" AND EXISTS (SELECT 1 FROM report_contribution_tags ct WHERE ct.report_id=r.id AND ct.dimension='contribution_type' AND ct.tag_code=${len(args)+1})\n"; args.append(contribution_type)
        if category:
            query += f" AND EXISTS (SELECT 1 FROM report_contribution_tags ct WHERE ct.report_id=r.id AND ct.dimension='category' AND ct.tag_code=${len(args)+1})\n"; args.append(category)
        if relevance_tag:
            query += f" AND EXISTS (SELECT 1 FROM report_contribution_tags ct WHERE ct.report_id=r.id AND ct.dimension='relevance' AND ct.tag_code=${len(args)+1})\n"; args.append(relevance_tag)
        if pipeline_version:
            query += f" AND r.pipeline_version=${len(args)+1}\n"; args.append(pipeline_version)
        if min_rating is not None:
            query += f" AND EXISTS (SELECT 1 FROM ratings rt WHERE rt.report_id=r.id AND rt.user_id=$2 AND rt.score >= ${len(args)+1})\n"; args.append(min_rating)
        if generated_from is not None:
            query += f" AND r.generated_at >= ${len(args)+1}\n"; args.append(generated_from)
        if generated_to is not None:
            query += f" AND r.generated_at <= ${len(args)+1}\n"; args.append(generated_to)
        if cursor_value is not None:
            query += f" AND (r.generated_at, r.id) < (${len(args)+1}, ${len(args)+2})\n"
            args.extend([cursor_value[0], cursor_value[1]])
        limit_position = len(args) + 1
        query += f" GROUP BY r.id, p.id ORDER BY r.generated_at DESC, r.id DESC LIMIT ${limit_position}"
        args.append(page_size + 1)

        async with self._pool.acquire() as conn:
            rows = await conn.fetch(query, *args)

        has_more = len(rows) > page_size
        selected = rows[:page_size]
        items = [
            ReportListItem(
                id=row["id"],
                paper_id=row["paper_id"],
                status=str(row["status"]),
                pipeline_version=str(row["pipeline_version"]),
                content_markdown=row["content_markdown"],
                signal_refs=list(row["signal_refs"] or []),
                title=str(row["title"]),
                authors=string_list(row["authors"]),
                categories=string_list(row["categories"]),
                relevance_tags=string_list(row["relevance_tags"]),
                contribution_types=string_list(row["contribution_types"]),
                rating=int(row["rating"]) if row["rating"] is not None else None,
                generated_at=row["generated_at"],
                version=row["version"] or 1,
            )
            for row in selected
        ]
        next_cursor = None
        if has_more and selected:
            last = selected[-1]
            next_cursor = encode_report_cursor(last["generated_at"], last["id"])
        return ReportPage(items=items, next_cursor=next_cursor)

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
