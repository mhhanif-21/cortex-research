"""Write operations for canonical papers, daily lists, and exclusions."""

from __future__ import annotations

import json
from datetime import date, datetime
from uuid import uuid4

import asyncpg

from core_service.domain.paper_repository import PaperConflictError


class PaperWriteMixin:
    """Mixin that persists canonical paper revisions and daily-list membership."""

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
        """Append one ranked item only when both the daily list and paper share the scope."""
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
        """Record an exclusion only for a paper owned by the same tenant and user."""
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
