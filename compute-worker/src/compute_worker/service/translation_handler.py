"""Handler job untuk job translation_batch."""
from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

from compute_worker.domain.job import Job, JobExecutionResult, JobOutcome
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.domain.translation import (
    TranslationBatchItem,
    TranslationBatchResult,
    TranslationError,
)
from compute_worker.integration.azure_translator_adapter import adapter_from_environment
from compute_worker.integration.llm_translation_fallback import llm_fallback_from_environment
from compute_worker.repository.notification_writer import insert_notification
from compute_worker.service.translation_batching import chunk_translation_items

LOGGER = logging.getLogger(__name__)


class TranslationJobHandler(JobHandler):
    """Claims and translates untranslated paper abstracts via Azure Translator.

    Args:
        pool_provider: Async callable yang mengembalikan pool database.
        translator_factory: Factory adapter Azure utama opsional.
        fallback_translator_factory: Factory fallback LLM opsional; default dari
            konfigurasi environment Gemini.
    """

    def __init__(
        self,
        pool_provider: Callable[[], Awaitable[object]],
        *,
        translator_factory: Callable[[], object] | None = None,
        fallback_translator_factory: Callable[[], object] | None = None,
    ) -> None:
        self._pool_provider = pool_provider
        self._translator_factory = translator_factory
        self._fallback_translator_factory = fallback_translator_factory or llm_fallback_from_environment

    async def handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        """Menangani job terjemahan abstrak paper."""
        pool_or_coro = self._pool_provider()
        pool: Any = await pool_or_coro if hasattr(pool_or_coro, "__await__") else pool_or_coro
        business_key = job.business_key or ""
        payload_ref = job.payload_ref or ""

        is_daily_list_job = "daily-list:" in business_key or "daily-lists/" in payload_ref
        daily_list_id: UUID | None = None

        async with pool.acquire() as conn:
            if is_daily_list_job:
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
                          AND (p.translation_status IS NULL OR p.translation_status = 'translation_pending')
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
                          AND (p.translation_status IS NULL OR p.translation_status = 'translation_pending')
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
                          AND (p.translation_status IS NULL OR p.translation_status = 'translation_pending')
                    ORDER BY p.created_at DESC
                    LIMIT 10
                    """,
                    job.tenant_id, job.user_id,
                )

            if not rows:
                # All papers already translated (inline path succeeded).
                # For daily-list jobs we still need to send the notification.
                if is_daily_list_job and daily_list_id is not None:
                    await _send_daily_list_notification(conn, job, daily_list_id)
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
                if is_daily_list_job and daily_list_id is not None:
                    await _send_daily_list_notification(conn, job, daily_list_id)
                return JobOutcome.SUCCEEDED

            current_chunk: list[TranslationBatchItem] = []
            try:
                adapter = (self._translator_factory or adapter_from_environment)()
                max_characters = int(adapter.max_characters)
                max_requests = max(1, int(adapter.max_requests))
                translatable: list[TranslationBatchItem] = []
                for item in items:
                    if len(item.abstract_en) > max_characters:
                        # Abstrak tunggal di atas batas ditandai degradasi agar batch lain tetap berjalan.
                        await _persist_translation_state(conn, job, item, None, "translation_unavailable")
                    else:
                        translatable.append(item)
                chunks = chunk_translation_items(translatable, max_characters=max_characters)
                for chunk in chunks[:max_requests]:
                    current_chunk = chunk
                    batch_result = await self._translate_chunk_with_fallback(conn, job, adapter, chunk)
                    for item in batch_result.items:
                        await _persist_translation_state(conn, job, item, item.abstract_id, item.status)
                if len(chunks) > max_requests:
                    # Sisa batch diproses pada attempt berikutnya agar batas request per run tetap dipatuhi.
                    return JobOutcome.RETRYABLE
                if is_daily_list_job and daily_list_id is not None:
                    await _send_daily_list_notification(conn, job, daily_list_id)
                return JobOutcome.SUCCEEDED
            except TranslationError as exc:
                LOGGER.warning("Translation batch failed: %s", exc)
                if exc.retryable:
                    return JobOutcome.RETRYABLE
                # Kegagalan terminal ditandai degraded agar paper tidak tertahan selamanya di status pending.
                if current_chunk:
                    await _mark_translation_unavailable(conn, job, current_chunk)
                if is_daily_list_job and daily_list_id is not None:
                    await _send_daily_list_notification(conn, job, daily_list_id)
                return JobOutcome.FAILED
            except Exception as exc:
                LOGGER.warning("Translation batch failed: %s", exc)
                return JobOutcome.RETRYABLE

    async def _translate_chunk_with_fallback(
        self,
        conn: Any,
        job: Job,
        adapter: Any,
        chunk: list[TranslationBatchItem],
    ) -> TranslationBatchResult:
        """Menerjemahkan satu chunk; memakai fallback LLM harian saat adapter utama gagal."""

        try:
            return await adapter.translate_batch(chunk)
        except Exception as exc:
            LOGGER.warning("Translation batch failed: %s", exc)
            fallback_result = await self._run_llm_fallback(conn, job, chunk)
            if fallback_result is not None:
                return fallback_result
            raise

    async def _run_llm_fallback(
        self,
        conn: Any,
        job: Job,
        chunk: list[TranslationBatchItem],
    ) -> TranslationBatchResult | None:
        """Menjalankan fallback LLM harian bila tersedia dan kuotanya belum terpakai."""

        factory = self._fallback_translator_factory
        if factory is None:
            return None
        try:
            fallback = factory()
            if fallback is None:
                return None
            if not await self._fallback_gate_allows(conn, job):
                return None
            result = await fallback.translate_batch(chunk)
        except Exception as exc:
            LOGGER.warning("Translation LLM fallback failed: %s", exc)
            return None
        if len(result.items) != len(chunk) or any(item.abstract_id is None for item in result.items):
            LOGGER.warning("Translation LLM fallback returned incomplete items")
            return None
        await self._record_fallback_usage(conn, job)
        return result

    async def _fallback_gate_allows(self, conn: Any, job: Job) -> bool:
        """Memeriksa kuota fallback LLM harian pada ledger kuota pengguna."""

        used = await conn.fetchval(
            """
            SELECT count(*) FROM quota_usage_log
            WHERE tenant_id = $1 AND user_id = $2
              AND capability = 'translation-fallback-batch' AND period_start = CURRENT_DATE
            """,
            job.tenant_id, job.user_id,
        )
        return int(used or 0) < 1

    async def _record_fallback_usage(self, conn: Any, job: Job) -> None:
        """Mencatat pemakaian satu unit kuota fallback LLM pada ledger harian."""

        await conn.execute(
            """
            INSERT INTO quota_usage_log(id,tenant_id,user_id,capability,provider,period_start,units,correlation_id)
            VALUES($1,$2,$3,'translation-fallback-batch','gemini',CURRENT_DATE,1,$4)
            """,
            uuid4(), job.tenant_id, job.user_id, job.correlation_id,
        )


async def _mark_translation_unavailable(conn: Any, job: Job, items: list[TranslationBatchItem]) -> None:
    """Menandai item chunk yang gagal terminal tanpa menghapus abstrak Inggris."""

    for item in items:
        await _persist_translation_state(conn, job, item, None, "translation_unavailable")


async def _persist_translation_state(
    conn: Any,
    job: Job,
    item: TranslationBatchItem,
    abstract_id: str | None,
    status: str,
) -> None:
    """Simpan hasil translasi satu paper tanpa mengubah abstrak Inggris kanonik."""
    await conn.execute(
        """
        UPDATE papers
        SET abstract_id = $1, translation_status = $2, updated_at = now(), version = version + 1
        WHERE tenant_id = $3 AND user_id = $4 AND arxiv_id = $5 AND source_revision = $6
        """,
        abstract_id, status, job.tenant_id, job.user_id, item.arxiv_id, item.revision,
    )


async def _send_daily_list_notification(conn: Any, job: Job, daily_list_id: UUID) -> None:
    """Insert a daily_list_ready notification idempotently after translation is done."""
    row = await conn.fetchrow(
        """
        SELECT dl.local_date, count(dli.id) AS paper_count
        FROM daily_lists dl
        JOIN daily_list_items dli ON dli.daily_list_id = dl.id
        WHERE dl.id = $1 AND dl.tenant_id = $2 AND dl.user_id = $3
        GROUP BY dl.local_date
        """,
        daily_list_id, job.tenant_id, job.user_id,
    )
    if row is None:
        LOGGER.warning("daily_list %s not found for notification dispatch", daily_list_id)
        return
    local_date = row["local_date"]
    paper_count = int(row["paper_count"])
    # Guard against duplicate notifications on job retry (notifications has no unique index).
    already_sent = await conn.fetchval(
        """
        SELECT EXISTS(
            SELECT 1 FROM notifications
            WHERE tenant_id=$1 AND user_id=$2 AND event_type='daily_list_ready'
              AND deep_link=$3
        )
        """,
        job.tenant_id, job.user_id, f"/daily-lists/{local_date.isoformat()}",
    )
    if already_sent:
        LOGGER.debug("daily_list_ready already sent for %s, skipping", local_date)
        return
    await insert_notification(
        conn,
        tenant_id=job.tenant_id,
        user_id=job.user_id,
        event_type="daily_list_ready",
        title="Daftar paper harian siap",
        body=f"{paper_count} paper siap ditinjau",
        deep_link=f"/daily-lists/{local_date.isoformat()}",
        correlation_id=job.correlation_id,
    )
    LOGGER.info(
        "daily_list_ready notification sent for daily_list=%s local_date=%s papers=%d",
        daily_list_id, local_date, paper_count,
    )



__all__ = ["TranslationJobHandler"]
