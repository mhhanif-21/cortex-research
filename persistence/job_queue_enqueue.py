"""Menyediakan primitif SQL bersama untuk penulisan antrean job."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from persistence.report_admission import REPORT_JOB_TYPES, lock_report_account, reserve_report_job

ConflictMode = Literal["nothing", "reschedule", "touch", "touch_now"]
ReturningMode = Literal["none", "job_id", "status"]

_INSERT_COLUMNS = """
    job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
    payload_ref, contract_version, status, priority, next_attempt_at,
    correlation_id, created_at, updated_at, version
"""


def build_enqueue_sql(
    *, conflict: ConflictMode, update_priority: bool, returning: ReturningMode
) -> str:
    """Menyusun pernyataan SQL sesuai kebijakan konflik dan hasil yang diminta."""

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
    returning: ReturningMode = "none",
) -> Any:
    """Menulis job idempoten melalui executor asyncpg dengan mode eksplisit."""

    job_id = job_id or uuid4()
    if job_type in REPORT_JOB_TYPES:
        if not executor.is_in_transaction():
            raise RuntimeError("report enqueue requires a transaction")
        await lock_report_account(executor, tenant_id, user_id)
        existing = await executor.fetchrow(
            """SELECT job_id,status FROM job_queue WHERE tenant_id=$1 AND user_id=$2
               AND job_type=$3 AND business_key=$4
               AND (idempotency_key=$5 OR status IN ('queued','running','retryable'))
               ORDER BY (idempotency_key=$5) DESC,created_at DESC LIMIT 1""",
            tenant_id,user_id,job_type,business_key,idempotency_key,
        )
        if existing is not None:
            return existing if returning != "none" else None
        await reserve_report_job(executor, tenant=tenant_id, user=user_id, job_id=job_id)

    sql = build_enqueue_sql(
        conflict=conflict,
        update_priority=update_priority,
        returning=returning,
    )
    args = (
        job_id,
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
    if returning == "none":
        await executor.execute(sql, *args)
        return None
    return await executor.fetchrow(sql, *args)


__all__ = ["ConflictMode", "ReturningMode", "build_enqueue_sql", "enqueue_job"]
