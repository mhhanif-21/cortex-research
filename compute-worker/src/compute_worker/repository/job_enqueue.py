"""Repository kanonik penulisan baris job_queue untuk seluruh jalur compute-worker."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

ConflictMode = Literal["nothing", "reschedule"]

_INSERT_COLUMNS = """
    job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
    payload_ref, contract_version, status, priority, next_attempt_at,
    correlation_id, created_at, updated_at, version
"""


async def enqueue_job(
    executor: Any,
    *,
    tenant_id: UUID,
    user_id: UUID,
    job_type: str,
    business_key: str,
    correlation_id: UUID,
    job_id: UUID | None = None,
    idempotency_key: str = "v1",
    payload_ref: str | None = None,
    contract_version: str = "core.v1",
    priority: int = 0,
    next_attempt_at: datetime | None = None,
    conflict: ConflictMode = "nothing",
    update_priority: bool = False,
) -> None:
    """Menulis satu job queued idempoten pada executor asyncpg apa pun.

    Args:
        conflict: `nothing` membiarkan baris lama; `reschedule` memperbarui
            next_attempt_at selama job masih berstatus queued.
    """

    if conflict == "nothing":
        conflict_clause = "DO NOTHING"
    elif conflict == "reschedule":
        priority_clause = ", priority = EXCLUDED.priority" if update_priority else ""
        conflict_clause = (
            "DO UPDATE SET"
            " next_attempt_at = EXCLUDED.next_attempt_at,"
            f" updated_at = now(){priority_clause},"
            " version = job_queue.version + 1"
            " WHERE job_queue.status = 'queued'"
        )
    else:
        raise ValueError(f"mode konflik tidak dikenal: {conflict}")

    sql = (
        f"INSERT INTO job_queue ({_INSERT_COLUMNS})"
        " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'queued', $9, $10, $11,"
        " now(), now(), 1)"
        f" ON CONFLICT (user_id, job_type, business_key, idempotency_key) {conflict_clause}"
    )
    await executor.execute(
        sql,
        job_id or uuid4(),
        tenant_id,
        user_id,
        job_type,
        business_key,
        idempotency_key,
        payload_ref,
        contract_version,
        priority,
        next_attempt_at,
        correlation_id,
    )


__all__ = [
    "ConflictMode",
    "enqueue_job",
]
