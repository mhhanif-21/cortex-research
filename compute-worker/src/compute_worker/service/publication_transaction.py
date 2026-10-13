"""Basis transaksi terkunci untuk publikasi laporan atomik seluruh writer produksi.

Writer artefak, format non-v2, dan v2 memakai kerangka yang sama: kunci baris job,
validasi lease, kunci baris paper, bangun payload lewat callback, lalu finalisasi
paper, exclusion, job, attempt, dan event dalam satu transaksi PostgreSQL.
Perbedaan semantik yang sah antar writer dinyatakan eksplisit pada spesifikasi.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from compute_worker.domain.job import Job, JobOutcome


@dataclass(frozen=True)
class PublicationMessages:
    """Teks error eksplisit per writer agar pesan lama tetap identik.

    Placeholder yang didukung: {status} pada pesan status job/paper dan
    {affected} pada pesan kegagalan jumlah baris yang terpengaruh.
    """

    job_missing: str
    job_scope: str
    job_not_running: str
    job_terminal: str | None
    lease_owner: str
    lease_expired: str
    paper_missing: str
    paper_scope: str
    paper_status: str
    paper_update: str
    job_update: str


@dataclass(frozen=True)
class PublicationTransactionSpec:
    """Perbedaan semantik yang eksplisit antar jalur publikasi laporan."""

    state_error: type[Exception]
    messages: PublicationMessages
    accepted_paper_statuses: tuple[str, ...]
    close_attempt: bool


@dataclass(frozen=True)
class PublicationContext:
    """Konteks baris job dan paper yang sudah terkunci untuk pembangun payload."""

    conn: Any
    job: Job
    worker_id: str
    now: datetime
    report_id: UUID
    paper_row: Any


DuplicateSuccessCallback = Callable[[Any, UUID], Awaitable[JobOutcome]]
EventPayloadBuilder = Callable[[PublicationContext], Awaitable[dict[str, Any]]]


async def run_publication_transaction(
    pool: Any,
    *,
    job: Job,
    paper_id: UUID,
    worker_id: str,
    now: datetime,
    spec: PublicationTransactionSpec,
    duplicate_success: DuplicateSuccessCallback,
    build_event_payload: EventPayloadBuilder,
) -> JobOutcome:
    """Menjalankan satu transaksi publikasi terkunci dengan payload dari callback.

    Raises:
        Exception: error state bertipe `spec.state_error` atau error database
            apa pun yang memicu rollback seluruh tulisan transaksi.
    """

    async with pool.acquire() as conn:
        async with conn.transaction():
            job_row = await conn.fetchrow(
                "SELECT * FROM job_queue WHERE job_id = $1 FOR UPDATE",
                job.id,
            )
            if job_row is None:
                raise spec.state_error(spec.messages.job_missing)

            status = str(job_row["status"])
            if status == "succeeded":
                return await duplicate_success(conn, job.id)
            if spec.messages.job_terminal is not None and status in {"failed", "cancelled"}:
                raise spec.state_error(spec.messages.job_terminal.format(status=status))
            _assert_job_scope_and_lease(job_row, job, worker_id, now, spec)

            paper_row = await _lock_paper_row(
                conn,
                paper_id=paper_id,
                tenant_id=job.tenant_id,
                user_id=job.user_id,
                spec=spec,
            )

            context = PublicationContext(
                conn=conn,
                job=job,
                worker_id=worker_id,
                now=now,
                report_id=uuid4(),
                paper_row=paper_row,
            )
            event_payload = await build_event_payload(context)

            await _mark_paper_report_ready(
                conn,
                paper_id=paper_row["id"],
                tenant_id=paper_row["tenant_id"],
                user_id=paper_row["user_id"],
                now=now,
                spec=spec,
            )
            await _insert_exclusion(
                conn,
                paper_id=paper_row["id"],
                tenant_id=paper_row["tenant_id"],
                user_id=paper_row["user_id"],
                now=now,
            )
            await _mark_job_succeeded(
                conn,
                job=job,
                tenant_id=paper_row["tenant_id"],
                user_id=paper_row["user_id"],
                worker_id=worker_id,
                now=now,
                spec=spec,
            )
            if spec.close_attempt:
                await _close_job_attempt(conn, job=job, now=now)
            await _insert_job_event(
                conn,
                job=job,
                payload=event_payload,
                now=now,
            )
    return JobOutcome.SUCCEEDED


async def _lock_paper_row(
    conn: Any,
    *,
    paper_id: UUID,
    tenant_id: UUID,
    user_id: UUID,
    spec: PublicationTransactionSpec,
) -> Any:
    """Mengunci dan memvalidasi baris paper terhadap scope publikasi."""

    paper_row = await conn.fetchrow(
        "SELECT id, tenant_id, user_id, status FROM papers WHERE id = $1 FOR UPDATE",
        paper_id,
    )
    if paper_row is None:
        raise spec.state_error(spec.messages.paper_missing)
    if paper_row["tenant_id"] != tenant_id or paper_row["user_id"] != user_id:
        raise spec.state_error(spec.messages.paper_scope)
    status = str(paper_row["status"])
    if status not in spec.accepted_paper_statuses:
        raise spec.state_error(spec.messages.paper_status.format(status=status))
    return paper_row


async def _mark_paper_report_ready(
    conn: Any,
    *,
    paper_id: UUID,
    tenant_id: UUID,
    user_id: UUID,
    now: datetime,
    spec: PublicationTransactionSpec,
) -> None:
    """Mengubah status paper menjadi report_ready atau memicu rollback."""

    updated = await conn.execute(
        """
        UPDATE papers
        SET status = 'report_ready', updated_at = $2, version = version + 1
        WHERE id = $1 AND tenant_id = $3 AND user_id = $4
          AND status::text = ANY($5::text[])
        """,
        paper_id,
        now,
        tenant_id,
        user_id,
        list(spec.accepted_paper_statuses),
    )
    _assert_affected(updated, "paper status update", spec)


async def _insert_exclusion(
    conn: Any,
    *,
    paper_id: UUID,
    tenant_id: UUID,
    user_id: UUID,
    now: datetime,
) -> None:
    """Mencatat exclusion idempoten agar paper tidak kembali ke antrean."""

    await conn.execute(
        """
        INSERT INTO exclusions
            (id, tenant_id, user_id, paper_id, reason,
             created_at, updated_at, version)
        VALUES ($1, $2, $3, $4, 'report_generated', $5, $5, 1)
        ON CONFLICT (user_id, paper_id) DO NOTHING
        """,
        uuid4(),
        tenant_id,
        user_id,
        paper_id,
        now,
    )


async def _mark_job_succeeded(
    conn: Any,
    *,
    job: Job,
    tenant_id: UUID,
    user_id: UUID,
    worker_id: str,
    now: datetime,
    spec: PublicationTransactionSpec,
) -> None:
    """Menutup job sebagai sukses hanya bila lease masih valid."""

    updated = await conn.execute(
        """
        UPDATE job_queue
        SET status = 'succeeded', error_reason = NULL,
            lease_owner = NULL, lease_expires_at = NULL,
            updated_at = $2, version = version + 1
        WHERE job_id = $1 AND tenant_id = $3 AND user_id = $4
          AND status = 'running' AND lease_owner = $5
          AND lease_expires_at > $2
        """,
        job.id,
        now,
        tenant_id,
        user_id,
        worker_id,
    )
    _assert_affected(updated, "job terminal update", spec)


async def _close_job_attempt(conn: Any, *, job: Job, now: datetime) -> None:
    """Menutup attempt berjalan yang cocok dengan nomor attempt job."""

    await conn.execute(
        """
        UPDATE job_attempts
        SET status = 'succeeded', finished_at = $3,
            error_code = NULL, updated_at = $3, version = version + 1
        WHERE job_id = $1 AND attempt_number = $2 AND finished_at IS NULL
        """,
        job.id,
        job.attempt_count,
        now,
    )


async def _insert_job_event(
    conn: Any, *, job: Job, payload: dict[str, Any], now: datetime
) -> None:
    """Mencatat event terminal job dengan payload spesifik writer."""

    await conn.execute(
        """
        INSERT INTO job_events
            (id, job_id, event_type, payload, correlation_id, created_at, updated_at)
        VALUES ($1, $2, 'job_succeeded', $3::jsonb, $4, $5, $5)
        """,
        uuid4(),
        job.id,
        json.dumps(payload, ensure_ascii=False),
        job.correlation_id,
        now,
    )


def _assert_job_scope_and_lease(
    row: Any,
    job: Job,
    worker_id: str,
    now: datetime,
    spec: PublicationTransactionSpec,
) -> None:
    """Memvalidasi scope job dan kepemilikan lease terhadap baris terkunci."""

    if row["tenant_id"] != job.tenant_id or row["user_id"] != job.user_id:
        raise spec.state_error(spec.messages.job_scope)
    status = str(row["status"])
    if status != "running":
        raise spec.state_error(spec.messages.job_not_running.format(status=status))
    if row["lease_owner"] != worker_id:
        raise spec.state_error(spec.messages.lease_owner)
    if row["lease_expires_at"] is None or row["lease_expires_at"] <= now:
        raise spec.state_error(spec.messages.lease_expired)


def _assert_affected(status: str, operation: str, spec: PublicationTransactionSpec) -> None:
    """Memastikan statement finalisasi mengubah tepat satu baris."""

    affected = int(status.split()[-1])
    if affected == 1:
        return
    message = (
        spec.messages.paper_update
        if operation == "paper status update"
        else spec.messages.job_update
    )
    raise spec.state_error(message.format(affected=affected))


__all__ = [
    "PublicationContext",
    "PublicationMessages",
    "PublicationTransactionSpec",
    "run_publication_transaction",
]
