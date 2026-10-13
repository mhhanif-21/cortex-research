"""Unit tests for TranslationJobHandler."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext
from compute_worker.domain.translation import (
    TranslationBatchItem,
    TranslationBatchResult,
    TranslationQuotaError,
    TranslationTimeoutError,
)
from compute_worker.integration.llm_translation_fallback import LlmFallbackTranslator
from compute_worker.service.translation_handler import TranslationJobHandler


class FakeConn:
    def __init__(self, rows):
        self.rows = rows
        self.executed = []
        self.quota_rows = 0

    async def fetch(self, query, *args):
        return self.rows

    async def fetchrow(self, query, *args):
        return {"local_date": date(2026, 1, 1), "paper_count": len(self.rows)}

    async def fetchval(self, query, *args):
        if "quota_usage_log" in query:
            return self.quota_rows
        return False

    async def execute(self, query, *args):
        self.executed.append((query, args))
        if "INSERT INTO quota_usage_log" in query:
            self.quota_rows += 1


class FakePool:
    def __init__(self, rows):
        self.conn = FakeConn(rows)

    def acquire(self):
        class Ctx:
            async def __aenter__(ctx_self):
                return self.conn
            async def __aexit__(ctx_self, *args):
                pass
        return Ctx()


@pytest.mark.asyncio
async def test_translation_handler_success():
    paper_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    fake_rows = [
        {
            "id": paper_id,
            "arxiv_id": "2609.12345",
            "source_revision": "v1",
            "title": "Test Paper",
            "authors": ["Author One"],
            "abstract_en": "Deep learning models are powerful.",
        }
    ]
    pool = FakePool(fake_rows)
    handler = TranslationJobHandler(lambda: pool)

    fake_result = TranslationBatchResult(
        items=[
            TranslationBatchItem(
                arxiv_id="2609.12345",
                revision="v1",
                title="Test Paper",
                abstract_en="Deep learning models are powerful.",
                abstract_id="Model deep learning sangat kuat.",
                source_url="https://arxiv.org/abs/2609.12345",
                source_hash="sha256:test",
                status="azure_translate",
            )
        ],
        translator_version="test-v1",
        request_count=1,
        retry_count=0,
        total_character_count=30,
    )

    mock_adapter = AsyncMock()
    mock_adapter.max_characters = 20000
    mock_adapter.max_requests = 1
    mock_adapter.translate_batch.return_value = fake_result

    with patch("compute_worker.service.translation_handler.adapter_from_environment", return_value=mock_adapter):
        now = datetime.now(timezone.utc)
        job = Job(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            user_id=user_id,
            type="translation_batch",
            business_key=f"daily-list:{uuid.uuid4()}",
            payload_ref="postgres://daily-lists/test",
            status="running",
            correlation_id=uuid.uuid4(),
            created_at=now,
            updated_at=now,
        )
        context = JobContext(
            worker_id="worker-test",
            correlation_id=job.correlation_id,
            deadline=now,
        )
        outcome = await handler.handle(job, context)
        assert outcome == JobOutcome.SUCCEEDED
        updates = [args for query, args in pool.conn.executed if "UPDATE papers" in query]
        notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
        assert len(updates) == 1
        assert "Model deep learning sangat kuat." in updates[0]
        assert len(notifications) == 1


@pytest.mark.asyncio
async def test_translation_handler_empty():
    pool = FakePool([])
    async def fake_pool_provider():
        return pool
    handler = TranslationJobHandler(fake_pool_provider)
    now = datetime.now(timezone.utc)
    job = Job(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        type="translation_batch",
        business_key=f"daily-list:{uuid.uuid4()}",
        status="running",
        correlation_id=uuid.uuid4(),
        created_at=now,
        updated_at=now,
    )
    context = JobContext(
        worker_id="worker-test",
        correlation_id=job.correlation_id,
        deadline=now,
    )
    outcome = await handler.handle(job, context)
    assert outcome == JobOutcome.SUCCEEDED
    notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
    assert len(notifications) == 1


class FakeAdapter:
    """Adapter uji yang menerjemahkan setiap item dan mencatat batch yang dikirim."""

    def __init__(self, *, max_characters: int, max_requests: int) -> None:
        self.max_characters = max_characters
        self.max_requests = max_requests
        self.calls: list[list[str]] = []

    async def translate_batch(self, items):
        self.calls.append([item.arxiv_id for item in items])
        return TranslationBatchResult(
            items=[
                item.model_copy(
                    update={
                        "abstract_id": f"Terjemahan {item.arxiv_id}",
                        "status": "azure_translate",
                        "character_count": len(item.abstract_en),
                    }
                )
                for item in items
            ],
            translator_version="test-v1",
            request_count=1,
            retry_count=0,
            total_character_count=sum(len(item.abstract_en) for item in items),
        )


def _daily_list_job() -> Job:
    now = datetime.now(timezone.utc)
    return Job(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        type="translation_batch",
        business_key=f"daily-list:{uuid.uuid4()}",
        payload_ref="postgres://daily-lists/test",
        status="running",
        correlation_id=uuid.uuid4(),
        created_at=now,
        updated_at=now,
    )


def _context(job: Job) -> JobContext:
    return JobContext(worker_id="worker-test", correlation_id=job.correlation_id, deadline=datetime.now(timezone.utc))


def _paper_row(index: int, abstract_length: int) -> dict:
    return {
        "id": uuid.uuid4(),
        "arxiv_id": f"2609.{index:05d}",
        "source_revision": "v1",
        "title": f"Paper {index}",
        "authors": ["Author One"],
        "abstract_en": "a" * abstract_length,
    }


@pytest.mark.asyncio
async def test_translation_handler_chunks_batches_beyond_character_budget():
    rows = [_paper_row(index, 400) for index in range(1, 11)]
    pool = FakePool(rows)
    adapter = FakeAdapter(max_characters=1000, max_requests=10)
    handler = TranslationJobHandler(lambda: pool, translator_factory=lambda: adapter)
    job = _daily_list_job()

    outcome = await handler.handle(job, _context(job))

    assert outcome == JobOutcome.SUCCEEDED
    assert len(adapter.calls) == 5
    assert all(len(call) <= 10 for call in adapter.calls)
    assert all(sum(len(row["abstract_en"]) for row in rows if row["arxiv_id"] in call) <= 1000 for call in adapter.calls)
    updates = [args for query, args in pool.conn.executed if "UPDATE papers" in query]
    assert len(updates) == 10
    assert all(args[0] for args in updates)
    notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
    assert len(notifications) == 1


@pytest.mark.asyncio
async def test_translation_handler_defers_remaining_chunks_to_next_attempt():
    rows = [_paper_row(index, 400) for index in range(1, 11)]
    pool = FakePool(rows)
    adapter = FakeAdapter(max_characters=1000, max_requests=1)
    handler = TranslationJobHandler(lambda: pool, translator_factory=lambda: adapter)
    job = _daily_list_job()

    outcome = await handler.handle(job, _context(job))

    assert outcome == JobOutcome.RETRYABLE
    assert len(adapter.calls) == 1
    updates = [args for query, args in pool.conn.executed if "UPDATE papers" in query]
    assert len(updates) == 2
    notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
    assert notifications == []


@pytest.mark.asyncio
async def test_translation_handler_degrades_oversized_abstract_and_notifies():
    rows = [_paper_row(1, 1500), _paper_row(2, 200)]
    pool = FakePool(rows)
    adapter = FakeAdapter(max_characters=1000, max_requests=1)
    handler = TranslationJobHandler(lambda: pool, translator_factory=lambda: adapter)
    job = _daily_list_job()

    outcome = await handler.handle(job, _context(job))

    assert outcome == JobOutcome.SUCCEEDED
    assert len(adapter.calls) == 1
    updates = [args for query, args in pool.conn.executed if "UPDATE papers" in query]
    degraded = [args for args in updates if args[0] is None]
    assert len(degraded) == 1
    assert degraded[0][1] == "translation_unavailable"
    notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
    assert len(notifications) == 1


class RaisingAdapter:
    """Adapter uji yang selalu gagal dengan error translasi bertipe."""

    def __init__(self, error: Exception) -> None:
        self.max_characters = 1000
        self.max_requests = 1
        self.error = error

    async def translate_batch(self, items):
        raise self.error


@pytest.mark.asyncio
async def test_translation_handler_terminal_error_fails_but_notifies():
    pool = FakePool([_paper_row(1, 200)])
    handler = TranslationJobHandler(
        lambda: pool,
        translator_factory=lambda: RaisingAdapter(TranslationQuotaError()),
    )
    job = _daily_list_job()

    outcome = await handler.handle(job, _context(job))

    assert outcome == JobOutcome.FAILED
    notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
    assert len(notifications) == 1


@pytest.mark.asyncio
async def test_translation_handler_retryable_error_defers_notification():
    pool = FakePool([_paper_row(1, 200)])
    handler = TranslationJobHandler(
        lambda: pool,
        translator_factory=lambda: RaisingAdapter(TranslationTimeoutError()),
    )
    job = _daily_list_job()

    outcome = await handler.handle(job, _context(job))

    assert outcome == JobOutcome.RETRYABLE
    notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
    assert notifications == []


class RecordingFallbackTransport:
    """Transport fallback uji yang mencatat batch dan mengembalikan terjemahan simulasi."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def __call__(self, texts: list[str]) -> list[str]:
        self.calls.append(list(texts))
        return [f"Terjemahan fallback {index + 1}" for index in range(len(texts))]


def _fallback_handler(pool: FakePool, transport: RecordingFallbackTransport) -> TranslationJobHandler:
    fallback = LlmFallbackTranslator(transport=transport)
    return TranslationJobHandler(
        lambda: pool,
        translator_factory=lambda: RaisingAdapter(TranslationTimeoutError()),
        fallback_translator_factory=lambda: fallback,
    )


@pytest.mark.asyncio
async def test_translation_handler_uses_llm_fallback_and_records_quota():
    pool = FakePool([_paper_row(1, 200)])
    transport = RecordingFallbackTransport()
    handler = _fallback_handler(pool, transport)
    job = _daily_list_job()

    outcome = await handler.handle(job, _context(job))

    assert outcome == JobOutcome.SUCCEEDED
    assert len(transport.calls) == 1
    updates = [args for query, args in pool.conn.executed if "UPDATE papers" in query]
    assert len(updates) == 1
    assert updates[0][0] == "Terjemahan fallback 1"
    assert updates[0][1] == "llm_fallback"
    quota_rows = [args for query, args in pool.conn.executed if "INSERT INTO quota_usage_log" in query]
    assert len(quota_rows) == 1
    assert pool.conn.quota_rows == 1
    notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
    assert len(notifications) == 1


@pytest.mark.asyncio
async def test_translation_handler_fallback_used_at_most_once_per_day():
    pool = FakePool([_paper_row(1, 200)])
    transport = RecordingFallbackTransport()
    handler = _fallback_handler(pool, transport)
    job = _daily_list_job()

    first = await handler.handle(job, _context(job))
    second = await handler.handle(job, _context(job))

    assert first == JobOutcome.SUCCEEDED
    assert second == JobOutcome.RETRYABLE
    assert len(transport.calls) == 1
    quota_rows = [args for query, args in pool.conn.executed if "INSERT INTO quota_usage_log" in query]
    assert len(quota_rows) == 1


@pytest.mark.asyncio
async def test_translation_handler_terminal_marks_unavailable_and_keeps_english():
    pool = FakePool([_paper_row(1, 200)])
    handler = TranslationJobHandler(
        lambda: pool,
        translator_factory=lambda: RaisingAdapter(TranslationQuotaError()),
        fallback_translator_factory=lambda: None,
    )
    job = _daily_list_job()

    outcome = await handler.handle(job, _context(job))

    assert outcome == JobOutcome.FAILED
    updates = [(query, args) for query, args in pool.conn.executed if "UPDATE papers" in query]
    assert len(updates) == 1
    query, args = updates[0]
    assert args[0] is None
    assert args[1] == "translation_unavailable"
    assert "abstract_en" not in query
    notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
    assert len(notifications) == 1


@pytest.mark.asyncio
async def test_translation_handler_without_fallback_keeps_legacy_behaviour(monkeypatch):
    monkeypatch.setenv("TRANSLATION_FALLBACK_ENABLED", "false")
    pool = FakePool([_paper_row(1, 200)])
    handler = TranslationJobHandler(
        lambda: pool,
        translator_factory=lambda: RaisingAdapter(TranslationTimeoutError()),
    )
    job = _daily_list_job()

    outcome = await handler.handle(job, _context(job))

    assert outcome == JobOutcome.RETRYABLE
    quota_rows = [query for query, _ in pool.conn.executed if "quota_usage_log" in query]
    assert quota_rows == []
    notifications = [args for query, args in pool.conn.executed if "INSERT INTO notifications" in query]
    assert notifications == []


@pytest.mark.asyncio
async def test_translation_handler_fallback_failure_keeps_legacy_behaviour():
    async def failing_transport(texts: list[str]) -> list[str]:
        raise RuntimeError("fallback provider unavailable")

    pool = FakePool([_paper_row(1, 200)])
    fallback = LlmFallbackTranslator(transport=failing_transport)
    handler = TranslationJobHandler(
        lambda: pool,
        translator_factory=lambda: RaisingAdapter(TranslationTimeoutError()),
        fallback_translator_factory=lambda: fallback,
    )
    job = _daily_list_job()

    outcome = await handler.handle(job, _context(job))

    assert outcome == JobOutcome.RETRYABLE
    quota_rows = [query for query, _ in pool.conn.executed if "quota_usage_log" in query]
    assert quota_rows == []
    updates = [args for query, args in pool.conn.executed if "UPDATE papers" in query]
    assert updates == []


def test_chunk_translation_items_respects_character_and_item_bounds():
    from compute_worker.service.translation_batching import chunk_translation_items

    items = [
        TranslationBatchItem(
            arxiv_id=f"2609.{index:05d}",
            revision="v1",
            title=f"Paper {index}",
            abstract_en="a" * length,
            source_url=f"https://arxiv.org/abs/2609.{index:05d}",
            source_hash="sha256:test",
        )
        for index, length in enumerate([600, 600, 600, 300, 300], start=1)
    ]

    chunks = chunk_translation_items(items, max_characters=1000)

    assert [sum(len(item.abstract_en) for item in chunk) for chunk in chunks] == [600, 600, 900, 300]
    assert all(len(chunk) <= 10 for chunk in chunks)
