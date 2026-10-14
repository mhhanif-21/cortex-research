"""Uji PostgreSQL untuk invariant keputusan dan pelatihan paper kanonik."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest
import pytest_asyncio

from core_service.infrastructure.paper_decision_persistence import persist_proxy_decision


@pytest_asyncio.fixture
async def db_pool() -> asyncpg.Pool:
    """Menyediakan PostgreSQL termigrasi untuk transaksi terisolasi test."""

    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], min_size=1, max_size=2,
        server_settings=TEST_DATABASE_SERVER_SETTINGS,
    )
    try:
        yield pool
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_proxy_decision_is_idempotent_and_keeps_caller_labels(db_pool: asyncpg.Pool) -> None:
    """Memastikan replay tidak menggandakan audit latih atau job skor."""

    async with db_pool.acquire() as connection:
        transaction = connection.transaction()
        await transaction.start()
        tenant_id, user_id, paper_id, correlation_id = (uuid4() for _ in range(4))
        mutation_id = f"canonical-persistence:{uuid4()}"
        try:
            await connection.execute(
                """
                INSERT INTO papers (
                    id, tenant_id, user_id, arxiv_id, source_revision,
                    title, authors, abstract_en, published_at, status
                ) VALUES ($1,$2,$3,$4,'v1','Persistence case','[]'::jsonb,'Abstract',$5,'processing')
                """,
                paper_id, tenant_id, user_id, f"{uuid4().int % 100000:05d}.12345",
                datetime.now(timezone.utc),
            )
            now = datetime.now(timezone.utc)
            decision_id = await persist_proxy_decision(
                connection,
                tenant_id=tenant_id,
                user_id=user_id,
                paper_id=paper_id,
                action="accept",
                mutation_id=mutation_id,
                label_source="custom_search",
                proxy_idempotency_key=mutation_id,
                correlation_id=correlation_id,
                created_at=now,
            )
            replay_id = await persist_proxy_decision(
                connection,
                tenant_id=tenant_id,
                user_id=user_id,
                paper_id=paper_id,
                action="defer",
                mutation_id=mutation_id,
                label_source="manual_arxiv",
                proxy_idempotency_key=mutation_id,
                correlation_id=correlation_id,
                created_at=now,
            )
            assert decision_id is not None
            assert replay_id is None
            decision = await connection.fetchrow(
                "SELECT action, score_source FROM triage_decisions WHERE id=$1",
                decision_id,
            )
            labels = await connection.fetch(
                "SELECT label_source, label_definition_version FROM training_examples WHERE paper_revision_id=$1",
                str(paper_id),
            )
            jobs = await connection.fetch(
                "SELECT payload_ref, idempotency_key FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type='triage.proxy_interest_score'",
                tenant_id, user_id,
            )
            assert tuple(decision.values()) == ("accept", "llm_proxy")
            assert [tuple(row.values()) for row in labels] == [("custom_search", "f134-t05")]
            assert len(jobs) == 1
            assert jobs[0]["idempotency_key"] == mutation_id
            assert '"score_range": [7, 10]' in jobs[0]["payload_ref"]
        finally:
            await transaction.rollback()
