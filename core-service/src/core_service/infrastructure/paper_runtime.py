"""Asyncpg persistence for the production paper and daily-list read capability."""

from __future__ import annotations

import base64
import json
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID, uuid4

import asyncpg

from contracts.api.v1.papers import DailyList, Paper, PaperPage
from core_service.domain.paper_repository import AsyncPaperReadRepository, PaperConflictError


class AsyncpgPaperRepository(AsyncPaperReadRepository):
    """Tenant- and user-scoped canonical paper, daily-list, and exclusion adapter."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @staticmethod
    def _uuid(value: str) -> UUID:
        try:
            return UUID(str(value))
        except (TypeError, ValueError) as exc:
            raise ValueError("paper scope identifiers must be UUIDs") from exc

    @staticmethod
    def _cursor(cursor: str | None) -> tuple[datetime, UUID] | None:
        if cursor is None:
            return None
        try:
            padded = cursor + "=" * (-len(cursor) % 4)
            value = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
            updated_at = datetime.fromisoformat(value["updated_at"])
            if updated_at.tzinfo is None:
                raise ValueError
            return updated_at, UUID(value["id"])
        except (KeyError, TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("invalid paper cursor") from exc

    @staticmethod
    def _next_cursor(row: asyncpg.Record) -> str:
        payload = json.dumps(
            {"updated_at": row["updated_at"].astimezone(timezone.utc).isoformat(), "id": str(row["id"])},
            separators=(",", ":"),
        ).encode("utf-8")
        return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")

    @staticmethod
    def _paper(row: asyncpg.Record) -> Paper:
        published_at = row["published_at"]
        if published_at is None:
            raise ValueError("canonical paper is missing published_at")
        return Paper(
            id=str(row["id"]),
            arxiv_id=str(row["arxiv_id"]),
            source_revision=str(row["source_revision"]),
            title=str(row["title"]),
            authors=list(row["authors"] or []),
            abstract_en=str(row["abstract_en"] or ""),
            abstract_id=row["abstract_id"],
            translation_status=row["translation_status"],
            published_at=published_at,
            status=str(row["status"]).upper(),
            version=int(row["version"]),
            updated_at=row["updated_at"] if "updated_at" in row else None,
            active_job_id=str(row["active_job_id"]) if "active_job_id" in row and row["active_job_id"] is not None else None,
            report_id=str(row["report_id"]) if "report_id" in row and row["report_id"] is not None else None,
            next_attempt_at=row["next_attempt_at"] if "next_attempt_at" in row and row["next_attempt_at"] is not None else None,
        )

    async def _page(
        self,
        *,
        tenant_id: str,
        user_id: str,
        cursor: str | None,
        page_size: int,
        status: str | None = None,
        rejected_since: bool = False,
    ) -> PaperPage:
        tenant_uuid, user_uuid = self._uuid(tenant_id), self._uuid(user_id)
        parsed_cursor = self._cursor(cursor)
        conditions = ["p.tenant_id = $1", "p.user_id = $2"]
        arguments: list[Any] = [tenant_uuid, user_uuid]
        if status is not None:
            arguments.append(status)
            conditions.append(f"p.status = ${len(arguments)}::paper_status")
        if rejected_since:
            conditions.append("p.updated_at >= now() - interval '7 days'")
        if parsed_cursor is not None:
            arguments.extend(parsed_cursor)
            conditions.append(f"(p.updated_at, p.id) < (${len(arguments) - 1}, ${len(arguments)})")
        arguments.append(page_size + 1)
        rows = await self._pool.fetch(
            f"""
            SELECT p.id, p.arxiv_id, p.source_revision, p.title, p.authors, p.abstract_en,
                   p.abstract_id, p.translation_status, p.published_at, p.status, p.version, p.updated_at,
                   (
                       SELECT j.job_id::text
                       FROM job_queue j
                       WHERE j.tenant_id = p.tenant_id
                         AND j.user_id = p.user_id
                         AND j.job_type = 'report_generation_v2'
                         AND j.business_key = CONCAT('report:html_single_paper_v2:', p.id)
                       ORDER BY j.created_at DESC
                       LIMIT 1
                   ) AS active_job_id,
                   (
                       SELECT r.id::text
                       FROM reports r
                       WHERE r.tenant_id = p.tenant_id
                         AND r.user_id = p.user_id
                         AND r.paper_id = p.id
                         AND r.deleted_at IS NULL
                       ORDER BY r.created_at DESC
                       LIMIT 1
                   ) AS report_id,
                   (
                       SELECT j.next_attempt_at
                       FROM job_queue j
                       WHERE j.tenant_id = p.tenant_id
                         AND j.user_id = p.user_id
                         AND j.job_type = 'report_generation_v2'
                         AND j.business_key = CONCAT('report:html_single_paper_v2:', p.id)
                       ORDER BY j.created_at DESC
                       LIMIT 1
                   ) AS next_attempt_at
            FROM papers p
            WHERE {' AND '.join(conditions)}
            ORDER BY p.updated_at DESC, p.id DESC
            LIMIT ${len(arguments)}
            """,
            *arguments,
        )
        next_cursor = self._next_cursor(rows[page_size - 1]) if len(rows) > page_size else None
        return PaperPage(items=[self._paper(row) for row in rows[:page_size]], next_cursor=next_cursor)

    async def list_papers(self, tenant_id: str, user_id: str, cursor: str | None, page_size: int) -> PaperPage:
        return await self._page(tenant_id=tenant_id, user_id=user_id, cursor=cursor, page_size=page_size)

    async def get_paper(self, tenant_id: str, user_id: str, paper_id: str) -> Paper | None:
        row = await self._pool.fetchrow(
            """
            SELECT id, arxiv_id, source_revision, title, authors, abstract_en, abstract_id,
                   translation_status, published_at, status, version, updated_at,
                   (
                       SELECT j.job_id::text
                       FROM job_queue j
                       WHERE j.tenant_id = papers.tenant_id
                         AND j.user_id = papers.user_id
                         AND j.job_type = 'report_generation_v2'
                         AND j.business_key = CONCAT('report:html_single_paper_v2:', papers.id)
                       ORDER BY j.created_at DESC
                       LIMIT 1
                   ) AS active_job_id,
                   (
                       SELECT r.id::text
                       FROM reports r
                       WHERE r.tenant_id = papers.tenant_id
                         AND r.user_id = papers.user_id
                         AND r.paper_id = papers.id
                         AND r.deleted_at IS NULL
                       ORDER BY r.created_at DESC
                       LIMIT 1
                   ) AS report_id,
                   (
                       SELECT j.next_attempt_at
                       FROM job_queue j
                       WHERE j.tenant_id = papers.tenant_id
                         AND j.user_id = papers.user_id
                         AND j.job_type = 'report_generation_v2'
                         AND j.business_key = CONCAT('report:html_single_paper_v2:', papers.id)
                       ORDER BY j.created_at DESC
                       LIMIT 1
                   ) AS next_attempt_at
            FROM papers
            WHERE id = $1 AND tenant_id = $2 AND user_id = $3
            """,
            self._uuid(paper_id), self._uuid(tenant_id), self._uuid(user_id),
        )
        return self._paper(row) if row is not None else None

    async def get_daily_list(self, tenant_id: str, user_id: str, local_date: date) -> DailyList | None:
        daily = await self._pool.fetchrow(
            """
            SELECT id, local_date, status
            FROM daily_lists
            WHERE tenant_id = $1 AND user_id = $2 AND local_date = $3
            """,
            self._uuid(tenant_id), self._uuid(user_id), local_date,
        )
        if daily is None:
            return None
        rows = await self._pool.fetch(
            """
            SELECT p.id, p.arxiv_id, p.source_revision, p.title, p.authors, p.abstract_en,
                   p.abstract_id, p.translation_status, p.published_at, p.status, p.version, p.updated_at,
                   (
                       SELECT j.job_id::text
                       FROM job_queue j
                       WHERE j.tenant_id = p.tenant_id
                         AND j.user_id = p.user_id
                         AND j.job_type = 'report_generation_v2'
                         AND j.business_key = CONCAT('report:html_single_paper_v2:', p.id)
                       ORDER BY j.created_at DESC
                       LIMIT 1
                   ) AS active_job_id,
                   (
                       SELECT r.id::text
                       FROM reports r
                       WHERE r.tenant_id = p.tenant_id
                         AND r.user_id = p.user_id
                         AND r.paper_id = p.id
                         AND r.deleted_at IS NULL
                       ORDER BY r.created_at DESC
                       LIMIT 1
                   ) AS report_id,
                   (
                       SELECT j.next_attempt_at
                       FROM job_queue j
                       WHERE j.tenant_id = p.tenant_id
                         AND j.user_id = p.user_id
                         AND j.job_type = 'report_generation_v2'
                         AND j.business_key = CONCAT('report:html_single_paper_v2:', p.id)
                       ORDER BY j.created_at DESC
                       LIMIT 1
                   ) AS next_attempt_at
            FROM daily_list_items item
            JOIN papers p ON p.id = item.paper_id
            WHERE item.daily_list_id = $1 AND item.tenant_id = $2 AND item.user_id = $3
              AND p.tenant_id = $2 AND p.user_id = $3
            ORDER BY item.rank NULLS LAST, item.id
            """,
            daily["id"], self._uuid(tenant_id), self._uuid(user_id),
        )
        return DailyList(
            id=str(daily["id"]), local_date=daily["local_date"], status=str(daily["status"] or "generated").upper(),
            items=[self._paper(row) for row in rows],
        )

    async def get_pending_papers(self, tenant_id: str, user_id: str, cursor: str | None, page_size: int) -> PaperPage:
        return await self._page(tenant_id=tenant_id, user_id=user_id, cursor=cursor, page_size=page_size, status="deferred")

    async def get_recent_rejected_papers(self, tenant_id: str, user_id: str, cursor: str | None, page_size: int) -> PaperPage:
        return await self._page(tenant_id=tenant_id, user_id=user_id, cursor=cursor, page_size=page_size, status="rejected", rejected_since=True)

    async def list_papers_by_status(self, tenant_id: str, user_id: str, status: str, cursor: str | None = None, page_size: int = 25) -> PaperPage:
        return await self._page(tenant_id=tenant_id, user_id=user_id, cursor=cursor, page_size=page_size, status=status)

    async def save_canonical_paper(
        self,
        *,
        paper_id: str,
        tenant_id: str,
        user_id: str,
        arxiv_id: str,
        source_revision: str,
        title: str,
        authors: list[str],
        abstract_en: str,
        published_at: datetime,
        status: str = "pending_triage",
    ) -> None:
        """Persist one canonical revision; the database uniqueness rule rejects duplicates."""
        try:
            await self._pool.execute(
                """
                INSERT INTO papers (
                    id, tenant_id, user_id, arxiv_id, source_revision, title, authors,
                    abstract_en, published_at, status
                ) VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, $9, $10::paper_status)
                """,
                self._uuid(paper_id), self._uuid(tenant_id), self._uuid(user_id), arxiv_id,
                source_revision, title, json.dumps(authors), abstract_en, published_at, status,
            )
        except asyncpg.UniqueViolationError as exc:
            raise PaperConflictError("canonical paper revision already exists") from exc

    async def create_daily_list(self, tenant_id: str, user_id: str, local_date: date) -> str:
        """Create exactly one scoped daily list per local date, returning its stable identifier."""
        tenant_uuid, user_uuid = self._uuid(tenant_id), self._uuid(user_id)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                row = await connection.fetchrow(
                    """
                    INSERT INTO daily_lists (id, tenant_id, user_id, local_date, status)
                    VALUES ($1, $2, $3, $4, 'generated')
                    ON CONFLICT (user_id, local_date) DO NOTHING
                    RETURNING id
                    """,
                    uuid4(), tenant_uuid, user_uuid, local_date,
                )
                if row is not None:
                    return str(row["id"])
                existing = await connection.fetchrow(
                    """
                    SELECT id FROM daily_lists
                    WHERE tenant_id = $1 AND user_id = $2 AND local_date = $3
                    """,
                    tenant_uuid, user_uuid, local_date,
                )
                if existing is None:
                    raise PaperConflictError("daily list belongs to a different tenant scope")
                return str(existing["id"])

    async def add_daily_list_item(
        self, *, daily_list_id: str, tenant_id: str, user_id: str, paper_id: str, rank: int
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO daily_list_items (id, tenant_id, user_id, daily_list_id, paper_id, rank)
            SELECT $1, $2, $3, $4, $5, $6
            WHERE EXISTS (
                SELECT 1 FROM daily_lists
                WHERE id = $4 AND tenant_id = $2 AND user_id = $3
            ) AND EXISTS (
                SELECT 1 FROM papers
                WHERE id = $5 AND tenant_id = $2 AND user_id = $3
            )
            ON CONFLICT (daily_list_id, paper_id) DO NOTHING
            """,
            uuid4(), self._uuid(tenant_id), self._uuid(user_id), self._uuid(daily_list_id),
            self._uuid(paper_id), rank,
        )

    async def exclude_paper(self, *, tenant_id: str, user_id: str, paper_id: str, reason: str) -> None:
        await self._pool.execute(
            """
            INSERT INTO exclusions (id, tenant_id, user_id, paper_id, reason)
            SELECT $1, $2, $3, $4, $5
            WHERE EXISTS (
                SELECT 1 FROM papers
                WHERE id = $4 AND tenant_id = $2 AND user_id = $3
            )
            ON CONFLICT (user_id, paper_id) DO NOTHING
            """,
            uuid4(), self._uuid(tenant_id), self._uuid(user_id), self._uuid(paper_id), reason,
        )
