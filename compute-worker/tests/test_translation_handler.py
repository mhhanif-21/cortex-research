"""Unit tests for TranslationJobHandler."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext
from compute_worker.domain.translation import TranslationBatchItem, TranslationBatchResult
from compute_worker.service.translation_handler import TranslationJobHandler


class FakeConn:
    def __init__(self, rows):
        self.rows = rows
        self.executed = []

    async def fetch(self, query, *args):
        return self.rows

    async def fetchrow(self, query, *args):
        return {"local_date": date(2026, 1, 1), "paper_count": len(self.rows)}

    async def fetchval(self, query, *args):
        return False

    async def execute(self, query, *args):
        self.executed.append((query, args))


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
