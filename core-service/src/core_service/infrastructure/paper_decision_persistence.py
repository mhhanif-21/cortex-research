"""Invarian transaksi keputusan terpilih dan contoh skor proxy paper."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from core_service.domain.job_queue_enqueue import enqueue_job


async def persist_proxy_decision(
    connection: Any,
    *,
    tenant_id: UUID,
    user_id: UUID,
    paper_id: UUID,
    action: str,
    mutation_id: str,
    label_source: str,
    proxy_idempotency_key: str,
    correlation_id: UUID,
    created_at: datetime | None = None,
) -> UUID | None:
    """Menyimpan keputusan idempoten, label caller, dan job skor dalam transaksi pemanggil."""

    timestamp_sql = "COALESCE($6, now())"
    decision = await connection.fetchrow(
        """
        INSERT INTO triage_decisions (
            id, tenant_id, user_id, paper_id, action,
            interest_score, score_source, client_mutation_id
        ) VALUES ($1,$2,$3,$4,$5,NULL,'llm_proxy',$6)
        ON CONFLICT(user_id, client_mutation_id) DO NOTHING
        RETURNING id
        """,
        uuid4(), tenant_id, user_id, paper_id, action, mutation_id,
    )
    if decision is None:
        return None

    decision_id = UUID(str(decision["id"]))
    await connection.execute(
        f"""
        INSERT INTO training_examples (
            id, tenant_id, user_id, paper_revision_id, interest_score,
            label_source, label_definition_version, created_at, updated_at
        ) VALUES ($1,$2,$3,$4,NULL,$5,'f134-t05',{timestamp_sql},{timestamp_sql})
        """,
        uuid4(), tenant_id, user_id, str(paper_id), label_source, created_at,
    )
    await enqueue_job(
        connection,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="triage.proxy_interest_score",
        business_key=f"triage-score:{decision_id}",
        idempotency_key=proxy_idempotency_key,
        payload_ref=json.dumps({"decision_id": str(decision_id), "score_range": [7, 10]}),
        contract_version="1.0",
        correlation_id=correlation_id,
        conflict="nothing",
    )
    return decision_id
