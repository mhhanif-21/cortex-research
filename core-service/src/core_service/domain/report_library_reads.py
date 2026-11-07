"""Pembacaan ringkasan laporan dan paginasi global berdasarkan urutan terpilih."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from uuid import UUID

from contracts.api.v1.report_pipeline import ReportListItem, ReportPage, ReportSort
from contracts.report_formats import READABLE_PIPELINE_VERSIONS, format_label
from contracts.arxiv_library_categories import library_category_terms
from core_service.domain.json_lists import string_list
from core_service.domain.report_cursor import decode_report_cursor, encode_report_cursor
from core_service.domain.report_pipeline_helpers import report_summary


class ReportLibraryReadMixin:
    """Menyajikan daftar ringan sambil mempertahankan pencarian isi di PostgreSQL."""

    async def list_reports(
        self, *, tenant_id: str, user_id: str, cursor: str | None, page_size: int,
        keyword: str | None = None, contribution_type: str | None = None, min_rating: int | None = None,
        category: str | None = None, relevance_tag: str | None = None, status: str | None = None,
        generated_from: datetime | None = None,
        generated_to: datetime | None = None,
        pipeline_version: str | None = None,
        sort: ReportSort = "newest",
        group_by_paper: bool = False,
        format_id: UUID | None = None,
    ) -> ReportPage:
        """Mendaftar laporan pengguna dengan filter dan paginasi."""
        context = hashlib.sha256(json.dumps({
            "tenant": tenant_id, "user": user_id, "keyword": keyword,
            "contribution_type": contribution_type, "min_rating": min_rating,
            "category": category, "relevance_tag": relevance_tag, "status": status,
            "generated_from": generated_from.isoformat() if generated_from else None,
            "generated_to": generated_to.isoformat() if generated_to else None,
            "pipeline_version": pipeline_version,
            "group_by_paper": group_by_paper,
            "format_id": str(format_id) if format_id else None,
        }, sort_keys=True).encode()).hexdigest()
        cursor_value = decode_report_cursor(cursor, sort=sort, context=context)
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)
        report_status = status or "report_ready"

        query = """
            SELECT r.id, r.paper_id, r.status, r.pipeline_version,r.format_id,r.format_revision,
                   (SELECT f.specification->>'name' FROM report_format_revisions f WHERE f.format_id=r.format_id AND f.revision=r.format_revision AND f.tenant_id=$1 AND f.user_id=$2) AS custom_format_name,
                   LEFT(r.content_markdown, 1024) AS summary_source,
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
                   (SELECT rt.score FROM ratings rt WHERE rt.report_id = r.id AND rt.tenant_id = $1 AND rt.user_id = $2) AS rating,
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
            tenant_uuid, user_uuid, report_status, list(READABLE_PIPELINE_VERSIONS)
        ]
        if format_id is not None:
            query += f" AND r.format_id=${len(args)+1}\n"
            args.append(format_id)
        if keyword:
            # Kata kunci menjangkau judul paper maupun isi laporan yang sudah tersimpan.
            query += f" AND (p.title ILIKE ${len(args)+1} OR r.content_markdown ILIKE ${len(args)+1})\n"
            args.append(f"%{keyword.strip()}%")
        if contribution_type:
            query += f" AND EXISTS (SELECT 1 FROM report_contribution_tags ct WHERE ct.report_id=r.id AND ct.dimension='contribution_type' AND ct.tag_code=${len(args)+1})\n"
            args.append(contribution_type)
        if category:
            terms = library_category_terms(category)
            if not terms:
                query += f" AND EXISTS (SELECT 1 FROM report_contribution_tags ct WHERE ct.report_id=r.id AND ct.dimension='category' AND ct.tag_code=${len(args)+1})\n"
                args.append(category)
            else:
                marker = f"${len(args)+1}::text[]"
                query += f""" AND (
                    EXISTS (SELECT 1 FROM report_contribution_tags ct JOIN reports cr ON cr.id=ct.report_id
                        WHERE cr.paper_id=p.id AND cr.tenant_id=$1 AND cr.user_id=$2
                        AND cr.deleted_at IS NULL AND ct.dimension='category' AND lower(ct.tag_code)=ANY({marker}))
                    OR EXISTS (SELECT 1 FROM daily_list_items di JOIN topic_slots ts ON ts.id=di.topic_slot_id
                        JOIN categories c ON c.id=ts.category_id WHERE di.paper_id=p.id
                        AND di.tenant_id=$1 AND di.user_id=$2
                        AND ts.tenant_id=$1 AND ts.user_id=$2 AND c.tenant_id=$1 AND c.user_id=$2 AND lower(c.name)=ANY({marker}))
                    OR EXISTS (SELECT 1 FROM custom_search_candidates cc JOIN custom_search_sessions cs ON cs.id=cc.session_id
                        WHERE cc.arxiv_id=p.arxiv_id AND cc.source_revision=p.source_revision
                        AND cc.tenant_id=$1 AND cc.user_id=$2
                        AND cs.tenant_id=$1 AND cs.user_id=$2 AND lower(cs.category_key)=ANY({marker}))
                )"""
                args.append(list(terms))
        if relevance_tag:
            query += f" AND EXISTS (SELECT 1 FROM report_contribution_tags ct WHERE ct.report_id=r.id AND ct.dimension='relevance' AND ct.tag_code=${len(args)+1})\n"
            args.append(relevance_tag)
        if pipeline_version:
            query += f" AND r.pipeline_version=${len(args)+1}\n"
            args.append(pipeline_version)
        if min_rating is not None:
            query += f" AND EXISTS (SELECT 1 FROM ratings rt WHERE rt.report_id=r.id AND rt.user_id=$2 AND rt.score >= ${len(args)+1})\n"
            args.append(min_rating)
        if generated_from is not None:
            query += f" AND r.generated_at >= ${len(args)+1}\n"
            args.append(generated_from)
        if generated_to is not None:
            query += f" AND r.generated_at <= ${len(args)+1}\n"
            args.append(generated_to)
        rating_key = "COALESCE((SELECT rt.score FROM ratings rt WHERE rt.report_id=r.id AND rt.tenant_id=$1 AND rt.user_id=$2), 0)"
        ascending = sort == "oldest"
        direction = "ASC" if ascending else "DESC"
        keys = "r.generated_at, r.id"
        order = f"r.generated_at {direction}, r.id {direction}"
        position = list(cursor_value[:2]) if cursor_value else []
        if sort == "highest_rated":
            keys = f"{rating_key}, r.generated_at, r.id"
            order = f"rating DESC NULLS LAST, {order}"
            position = [cursor_value[2], *position] if cursor_value else []
        if group_by_paper:
            # Pengelompokan mendahului cursor agar format lain tidak menjadi item halaman baru.
            query = (
                "WITH eligible AS (" + query + " GROUP BY r.id,p.id), ranked AS ("
                "SELECT eligible.*, max(COALESCE(rating,0)) OVER (PARTITION BY paper_id) AS paper_rating "
                "FROM eligible), grouped AS (SELECT DISTINCT ON (paper_id) * FROM ranked "
                "ORDER BY paper_id,generated_at DESC,id DESC) SELECT * FROM grouped r WHERE true"
            )
            if sort == "highest_rated":
                keys = "r.paper_rating, r.generated_at, r.id"
                order = "r.paper_rating DESC, r.generated_at DESC, r.id DESC"
        if cursor_value is not None:
            placeholders = ", ".join(f"${len(args)+i+1}" for i in range(len(position)))
            query += f" AND ({keys}) {'>' if ascending else '<'} ({placeholders})\n"
            args.extend(position)
        query += ("" if group_by_paper else " GROUP BY r.id, p.id") + f" ORDER BY {order} LIMIT ${len(args)+1}"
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
                format_id=row["format_id"], format_revision=row["format_revision"],
                format_label=row["custom_format_name"] or format_label(str(row["pipeline_version"])),
                summary=report_summary(row["summary_source"]),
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
            next_cursor = encode_report_cursor(
                last["generated_at"], last["id"], sort=sort,
                rating=(last["paper_rating"] if group_by_paper else last["rating"]) or 0, context=context,
            )
        return ReportPage(items=items, next_cursor=next_cursor)

