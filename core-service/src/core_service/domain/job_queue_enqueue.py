"""Repository kanonik penulisan baris job_queue untuk seluruh jalur core-service."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

ConflictMode = Literal["nothing", "reschedule", "touch", "touch_now"]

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
    returning: Literal["none", "job_id", "status"] = "none",
) -> Any:
    """Menulis satu job queued idempoten dengan mode konflik yang eksplisit.

    Args:
        conflict: `nothing` (biarkan baris lama), `reschedule` (perbarui jadwal
            selama masih queued), atau `touch` (sentuh updated_at tanpa ubah data).
        returning: mode RETURNING untuk pemanggil yang membutuhkan baris hasil.

    Returns:
        Baris hasil RETURNING, atau None bila tidak meminta returning.
    """

    sql = _build_sql(conflict=conflict, update_priority=update_priority, returning=returning)
    args = [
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
    ]
    if returning == "none":
        await executor.execute(sql, *args)
        return None
    return await executor.fetchrow(sql, *args)


def _build_sql(
    *, conflict: ConflictMode, update_priority: bool, returning: str
) -> str:
    """Menyusun SQL kanonik berdasarkan mode konflik dan RETURNING yang dipilih."""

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
    elif conflict == "touch":
        conflict_clause = "DO UPDATE SET updated_at = job_queue.updated_at"
    elif conflict == "touch_now":
        conflict_clause = "DO UPDATE SET updated_at = now()"
    else:
        raise ValueError(f"mode konflik tidak dikenal: {conflict}")

    returning_clause = ""
    if returning == "job_id":
        returning_clause = " RETURNING job_id"
    elif returning == "status":
        returning_clause = " RETURNING job_id, status"
    return (
        f"INSERT INTO job_queue ({_INSERT_COLUMNS})"
        " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'queued', $9, $10, $11,"
        " now(), now(), 1)"
        f" ON CONFLICT (user_id, job_type, business_key, idempotency_key) {conflict_clause}"
        f"{returning_clause}"
    )


__all__ = [
    "ConflictMode",
    "enqueue_job",
]
