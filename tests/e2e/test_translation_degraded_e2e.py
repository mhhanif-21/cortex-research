"""E2E degradasi translasi: fallback LLM harian dan penandaan unavailable."""

from __future__ import annotations

from uuid import UUID

import pytest

from compute_worker.domain.translation import (
    TranslationBatchItem,
    TranslationBatchResult,
    TranslationError,
)

from tests.e2e import seed


class _FailingPrimaryTranslator:
    """Adapter utama deterministik yang selalu gagal sesuai mode retryable."""

    max_characters = 20000
    max_requests = 2

    def __init__(self, *, retryable: bool) -> None:
        self._retryable = retryable

    async def translate_batch(self, items: list[TranslationBatchItem]) -> TranslationBatchResult:
        """Melempar TranslationError dengan klasifikasi terminal atau retryable."""

        raise TranslationError(
            "primary translator unavailable",
            retryable=self._retryable,
            category="upstream_error" if self._retryable else "credential_error",
        )


class _RecordingFallbackTranslator:
    """Fallback LLM deterministik yang menghitung pemanggilan batch."""

    def __init__(self) -> None:
        self.calls = 0

    async def translate_batch(self, items: list[TranslationBatchItem]) -> TranslationBatchResult:
        """Menghasilkan terjemahan llm_fallback dan mencatat satu pemanggilan."""

        self.calls += 1
        translated = [
            item.model_copy(
                update={
                    "abstract_id": f"[llm] {item.abstract_en}",
                    "status": "llm_fallback",
                    "character_count": len(item.abstract_en),
                }
            )
            for item in items
        ]
        return TranslationBatchResult(
            items=translated,
            translator_version="llm-fallback-e2e-v1",
            request_count=1,
            retry_count=0,
            total_character_count=sum(len(item.abstract_en) for item in items),
        )


def _translation_handler(harness):
    """Mengambil handler translation_batch asli yang terdaftar di router worker."""

    return harness.router._handlers["translation_batch"]


async def _mark_pending(pool, tenant_id: UUID, user_id: UUID, arxiv_id: str) -> None:
    """Menetapkan satu paper ke status translation_pending tanpa abstrak Indonesia."""

    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE papers SET translation_status='translation_pending', abstract_id=NULL
               WHERE tenant_id=$1 AND user_id=$2 AND arxiv_id=$3""",
            tenant_id,
            user_id,
            arxiv_id,
        )


async def _enqueue_translation(harness, tenant_id: UUID, user_id: UUID, suffix: str) -> UUID:
    """Mengantrekan job translation_batch generik untuk scope pengguna."""

    return await seed.enqueue_job(
        harness.pool,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="translation_batch",
        business_key=f"translation_batch:{suffix}",
        payload_ref=f"postgres://translation_batch/{suffix}",
    )


async def _paper_rows(pool, tenant_id: UUID, user_id: UUID, arxiv_ids: tuple[str, ...]) -> list:
    """Membaca keadaan translasi paper terpilih untuk verifikasi hasil job."""

    async with pool.acquire() as conn:
        return await conn.fetch(
            """SELECT arxiv_id, abstract_en, abstract_id, translation_status FROM papers
               WHERE tenant_id=$1 AND user_id=$2 AND arxiv_id = ANY($3::text[])""",
            tenant_id,
            user_id,
            list(arxiv_ids),
        )


@pytest.mark.asyncio
async def test_fallback_translates_pending_papers_and_records_daily_quota(harness, monkeypatch):
    """Adapter utama gagal; fallback LLM menandai llm_fallback dan menambah kuota satu unit."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    arxiv_ids = ("2601.91001", "2601.91002")
    await seed.seed_papers(harness.pool, tenant_id, user_id, arxiv_ids)
    for arxiv_id in arxiv_ids:
        await _mark_pending(harness.pool, tenant_id, user_id, arxiv_id)

    handler = _translation_handler(harness)
    primary = _FailingPrimaryTranslator(retryable=True)
    fallback = _RecordingFallbackTranslator()
    monkeypatch.setattr(handler, "_translator_factory", lambda: primary)
    monkeypatch.setattr(handler, "_fallback_translator_factory", lambda: fallback)

    job_id = await _enqueue_translation(harness, tenant_id, user_id, "fallback-ok")
    await harness.drain()

    rows = {
        str(row["arxiv_id"]): row
        for row in await _paper_rows(harness.pool, tenant_id, user_id, arxiv_ids)
    }
    for arxiv_id in arxiv_ids:
        row = rows[arxiv_id]
        assert row["translation_status"] == "llm_fallback"
        assert row["abstract_id"] == f"[llm] Abstract {arxiv_id}"
        assert row["abstract_en"] == f"Abstract {arxiv_id}"
    assert fallback.calls == 1

    async with harness.pool.acquire() as conn:
        quota = await conn.fetchval(
            """SELECT count(*) FROM quota_usage_log
               WHERE tenant_id=$1 AND user_id=$2 AND capability='translation-fallback-batch'
                 AND period_start=CURRENT_DATE""",
            tenant_id,
            user_id,
        )
        job_status = await conn.fetchval("SELECT status FROM job_queue WHERE job_id=$1", job_id)

    assert quota == 1
    assert job_status == "succeeded"


@pytest.mark.asyncio
async def test_daily_gate_blocks_second_fallback_same_day(harness, monkeypatch):
    """Kuota fallback harian habis; job kedua tidak memanggil fallback dan tetap retryable."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_papers(harness.pool, tenant_id, user_id, ("2601.92001",))
    await _mark_pending(harness.pool, tenant_id, user_id, "2601.92001")

    handler = _translation_handler(harness)
    primary = _FailingPrimaryTranslator(retryable=True)
    fallback = _RecordingFallbackTranslator()
    monkeypatch.setattr(handler, "_translator_factory", lambda: primary)
    monkeypatch.setattr(handler, "_fallback_translator_factory", lambda: fallback)

    await _enqueue_translation(harness, tenant_id, user_id, "gate-first")
    await harness.drain()
    assert fallback.calls == 1

    await seed.seed_papers(harness.pool, tenant_id, user_id, ("2601.92002",))
    await _mark_pending(harness.pool, tenant_id, user_id, "2601.92002")

    second_job = await _enqueue_translation(harness, tenant_id, user_id, "gate-second")
    await harness.drain()

    rows = {
        str(row["arxiv_id"]): row
        for row in await _paper_rows(
            harness.pool, tenant_id, user_id, ("2601.92001", "2601.92002")
        )
    }
    assert fallback.calls == 1
    assert rows["2601.92001"]["translation_status"] == "llm_fallback"
    assert rows["2601.92002"]["translation_status"] == "translation_pending"
    assert rows["2601.92002"]["abstract_id"] is None
    assert rows["2601.92002"]["abstract_en"] == "Abstract 2601.92002"

    async with harness.pool.acquire() as conn:
        second_status = await conn.fetchval(
            "SELECT status FROM job_queue WHERE job_id=$1", second_job
        )

    assert second_status == "retryable"


@pytest.mark.asyncio
async def test_terminal_primary_failure_marks_translation_unavailable(harness, monkeypatch):
    """Kegagalan terminal tanpa fallback menandai translation_unavailable dan job failed."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_papers(harness.pool, tenant_id, user_id, ("2601.93001",))
    await _mark_pending(harness.pool, tenant_id, user_id, "2601.93001")

    handler = _translation_handler(harness)
    primary = _FailingPrimaryTranslator(retryable=False)
    monkeypatch.setattr(handler, "_translator_factory", lambda: primary)
    monkeypatch.setattr(handler, "_fallback_translator_factory", None)

    job_id = await _enqueue_translation(harness, tenant_id, user_id, "terminal")
    await harness.drain()

    rows = await _paper_rows(harness.pool, tenant_id, user_id, ("2601.93001",))
    row = rows[0]
    assert row["translation_status"] == "translation_unavailable"
    assert row["abstract_id"] is None
    assert row["abstract_en"] == "Abstract 2601.93001"

    async with harness.pool.acquire() as conn:
        job_status = await conn.fetchval("SELECT status FROM job_queue WHERE job_id=$1", job_id)
        quota = await conn.fetchval(
            """SELECT count(*) FROM quota_usage_log
               WHERE tenant_id=$1 AND user_id=$2 AND capability='translation-fallback-batch'""",
            tenant_id,
            user_id,
        )

    assert job_status == "failed"
    assert quota == 0
