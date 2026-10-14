"""Menyediakan wrapper kompatibel core-service untuk penulisan antrean job."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from persistence.job_queue_enqueue import (
    ConflictMode,
    ReturningMode,
    build_enqueue_sql,
    enqueue_job as enqueue_shared_job,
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
    """Menulis job melalui primitif bersama tanpa mengubah API layanan."""

    return await enqueue_shared_job(
        executor,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type=job_type,
        business_key=business_key,
        correlation_id=correlation_id,
        job_id=job_id,
        idempotency_key=idempotency_key,
        payload_ref=payload_ref,
        contract_version=contract_version,
        priority=priority,
        next_attempt_at=next_attempt_at,
        conflict=conflict,
        update_priority=update_priority,
        returning=returning,
    )


def _build_sql(
    *,
    conflict: ConflictMode,
    update_priority: bool,
    returning: Literal["none", "job_id", "status"],
) -> str:
    """Mempertahankan helper SQL internal yang digunakan modul legacy."""

    return build_enqueue_sql(
        conflict=conflict,
        update_priority=update_priority,
        returning=returning,
    )


__all__ = ["ConflictMode", "enqueue_job"]
