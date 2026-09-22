"""Job handler for translation_batch jobs."""
from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from compute_worker.domain.job import Job, JobExecutionResult, JobOutcome
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.domain.translation import TranslationBatchItem
from compute_worker.integration.azure_translator_adapter import adapter_from_environment

LOGGER = logging.getLogger(__name__)


class TranslationJobHandler(JobHandler):
    """Claims and translates untranslated paper abstracts via Azure Translator."""

    def __init__(self, pool_provider: Callable[[], Awaitable[object]]) -> None:
        self._pool_provider = pool_provider

    async def handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        pool_or_coro = self._pool_provider()
        pool: Any = await pool_or_coro if hasattr(pool_or_coro, "__await__") else pool_or_coro
        business_key = job.business_key or ""
        payload_ref = job.payload_ref or ""

        async with pool.acquire() as conn:
            if "daily-list:" in business_key or "daily-lists/" in payload_ref:
                raw_id = (
                    business_key.replace("daily-list:", "").strip()
                    if "daily-list:" in business_key
                    else payload_ref.split("daily-lists/")[-1].strip()
                )
                try:
                    daily_list_id = UUID(raw_id)
                    rows = await conn.fetch(
                        """
                        SELECT p.id, p.arxiv_id, p.source_revision, p.title, p.authors, p.abstract_en
                        FROM papers p
                        JOIN daily_list_items d ON d.paper_id = p.id
                        WHERE d.daily_list_id = $1 AND p.tenant_id = $2 AND p.user_id = $3
                          AND p.abstract_id IS NULL
                        """,
                        daily_list_id, job.tenant_id, job.user_id,
                    )
                except ValueError:
                    rows = []
            elif "paper:" in business_key:
                raw_id = business_key.replace("paper:", "").strip()
                try:
                    paper_id = UUID(raw_id)
                    rows = await conn.fetch(
                        """
                        SELECT p.id, p.arxiv_id, p.source_revision, p.title, p.authors, p.abstract_en
                        FROM papers p
                        WHERE p.id = $1 AND p.tenant_id = $2 AND p.user_id = $3 AND p.abstract_id IS NULL
                        """,
                        paper_id, job.tenant_id, job.user_id,
                    )
                except ValueError:
                    rows = []
            else:
                rows = await conn.fetch(
                    """
                    SELECT p.id, p.arxiv_id, p.source_revision, p.title, p.authors, p.abstract_en
                    FROM papers p
                    WHERE p.tenant_id = $1 AND p.user_id = $2 AND p.abstract_id IS NULL
                    ORDER BY p.created_at DESC
                    LIMIT 10
                    """,
                    job.tenant_id, job.user_id,
                )

            if not rows:
                return JobOutcome.SUCCEEDED

            items: list[TranslationBatchItem] = []
            for r in rows:
                abstract_en = r["abstract_en"] or ""
                if not abstract_en.strip():
                    continue
                sh = f"sha256:{hashlib.sha256(abstract_en.encode('utf-8')).hexdigest()}"
                arxiv_id = str(r["arxiv_id"])
                items.append(
                    TranslationBatchItem(
                        arxiv_id=arxiv_id,
                        revision=r["source_revision"],
                        title=r["title"],
                        abstract_en=abstract_en,
                        source_url=f"https://arxiv.org/abs/{arxiv_id}",
                        source_hash=sh,
                        status="translation_pending",
                    )
                )

            if not items:
                return JobOutcome.SUCCEEDED

            try:
                adapter = adapter_from_environment()
                batch_result = await adapter.translate_batch(items)
                for item in batch_result.items:
                    if item.abstract_id:
                        await conn.execute(
                            """
                            UPDATE papers
                            SET abstract_id = $1, translation_status = $2, updated_at = now(), version = version + 1
                            WHERE tenant_id = $3 AND user_id = $4 AND arxiv_id = $5 AND source_revision = $6
                            """,
                            item.abstract_id, item.status, job.tenant_id, job.user_id, item.arxiv_id, item.revision,
                        )
                return JobOutcome.SUCCEEDED
            except Exception as exc:
                LOGGER.warning("Translation batch failed: %s", exc)
                return JobOutcome.RETRYABLE


__all__ = ["TranslationJobHandler"]
