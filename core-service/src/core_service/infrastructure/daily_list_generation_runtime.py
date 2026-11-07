"""Adapter asyncpg generate batch daftar harian beserta exclusion sisa paper."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID, uuid4
from persistence.report_admission import lock_report_account

from contracts.api.v1.daily_generation import DailyListGenerateResponse, DailyListGeneratedPaper
from core_service.domain.daily_list_generation import (
    DailyListGenerationConflictError,
    DailyListGenerationRepository,
    DailyListNotFoundError,
    DailyListUnknownPaperError,
)
from core_service.domain.job_queue_enqueue import enqueue_job
from persistence.report_format_selection import resolve_report_format, enqueue_selected_report
from core_service.infrastructure.daily_list_decision_support import (
    exclude_unselected,
    persist_user_decisions,
)
from core_service.infrastructure.paper_decision_persistence import persist_proxy_decision


REPORT_JOB_TYPE = "report_generation_v2"
UNSELECTED_EXCLUSION_REASON = "unselected_daily"
ELIGIBLE_PAPER_STATUSES = (
    "offered",
    "discovered",
    "pending_triage",
    "accepted",
    "deferred",
    "report_failed",
    "report_ready",
)
EXCLUDABLE_PAPER_STATUSES = ("offered", "discovered", "pending_triage", "accepted", "deferred")


class AsyncpgDailyListGenerationRepository(DailyListGenerationRepository):
    """Menerapkan Keputusan 1 pada generate batch daftar harian secara atomik."""

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgDailyListGenerationRepository."""
        self._pool = pool

    async def generate(
        self,
        *,
        tenant_id: str,
        user_id: str,
        local_date: date,
        paper_ids: list[UUID],
        pipeline_version: Optional[str],
        idempotency_key: str,
        correlation_id: UUID,
        format_id: UUID | None = None, format_revision: int | None = None,
    ) -> DailyListGenerateResponse:
        """Memvalidasi pilihan pengguna, menjadwalkan laporan, dan mengecualikan sisanya."""

        tenant, user = UUID(tenant_id), UUID(user_id)
        now = datetime.now(timezone.utc)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await lock_report_account(conn, tenant, user)
                # Kunci per pengguna mencegah balapan dengan triase dan generate ganda.
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                    f"daily-list-generation:{user_id}",
                )
                daily_list = await conn.fetchrow(
                    """
                    SELECT id, available_at, expires_at, finalized_at FROM daily_lists
                    WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3
                    FOR UPDATE
                    """,
                    tenant,
                    user,
                    local_date,
                )
                if daily_list is None:
                    raise DailyListNotFoundError("Daily list not found")
                list_id = UUID(str(daily_list["id"]))
                items = await conn.fetch(
                    """
                    SELECT item.id AS item_id, item.paper_id, paper.title, paper.status
                    FROM daily_list_items item
                    JOIN papers paper
                      ON paper.id=item.paper_id AND paper.tenant_id=item.tenant_id
                     AND paper.user_id=item.user_id
                    WHERE item.daily_list_id=$1 AND item.tenant_id=$2 AND item.user_id=$3
                    ORDER BY item.rank, item.id
                    """,
                    list_id,
                    tenant,
                    user,
                )
                by_paper = {UUID(str(row["paper_id"])): row for row in items}
                unknown = [str(pid) for pid in paper_ids if pid not in by_paper]
                if unknown:
                    raise DailyListUnknownPaperError("Paper is not part of the daily list: " + ", ".join(sorted(unknown)))
                selected = set(paper_ids)
                replay = await self._load_exact_replay(
                    conn, tenant, user, list_id, idempotency_key, paper_ids, by_paper,
                    requested_pipeline=pipeline_version, requested_format=format_id, requested_revision=format_revision,
                )
                if replay is not None:
                    return replay
                deadline = daily_list["expires_at"]
                if deadline is None:
                    available_at = daily_list["available_at"]
                    deadline = available_at + timedelta(hours=24) if available_at else None
                if deadline is not None and deadline <= now:
                    raise DailyListGenerationConflictError("Daily list selection has expired")
                if daily_list["finalized_at"] is not None:
                    raise DailyListGenerationConflictError("Daily list selection is already finalized")
                selection = await resolve_report_format(conn, tenant, user, pipeline_version, format_id=format_id, revision=format_revision)
                pipeline_version = selection.pipeline_version
                generated: list[DailyListGeneratedPaper] = []
                for index, paper_id in enumerate(paper_ids):
                    row = by_paper[paper_id]
                    title = str(row["title"] or "")
                    business_key = selection.business_key(paper_id)
                    per_paper_key = f"{idempotency_key}:{paper_id}"
                    existing = await conn.fetchrow(
                        """
                        SELECT job_id FROM job_queue
                        WHERE user_id=$1 AND job_type=$2 AND business_key=$3 AND idempotency_key=$4
                        """,
                        user,
                        selection.job_type,
                        business_key,
                        per_paper_key,
                    )
                    if existing is not None:
                        generated.append(
                            DailyListGeneratedPaper(paper_id=str(paper_id), job_id=str(existing["job_id"]), title=title)
                        )
                        continue
                    active = await conn.fetchrow(
                        """
                        SELECT job_id FROM job_queue
                        WHERE user_id=$1 AND job_type=$2 AND business_key=$3
                          AND status IN ('queued', 'running', 'retryable')
                        ORDER BY created_at DESC LIMIT 1
                        """,
                        user,
                        selection.job_type,
                        business_key,
                    )
                    if active is not None:
                        generated.append(
                            DailyListGeneratedPaper(paper_id=str(paper_id), job_id=str(active["job_id"]), title=title)
                        )
                        continue
                    if str(row["status"]) not in ELIGIBLE_PAPER_STATUSES:
                        raise DailyListGenerationConflictError(
                            f"paper status {row['status']} is not eligible for report generation"
                        )
                    updated = await conn.execute(
                        """
                        UPDATE papers
                        SET status='processing', updated_at=now(), version=version+1
                        WHERE id=$1 AND tenant_id=$2 AND user_id=$3
                          AND status::text = ANY($4::text[])
                        """,
                        paper_id,
                        tenant,
                        user,
                        list(ELIGIBLE_PAPER_STATUSES),
                    )
                    if updated.endswith("0"):
                        raise DailyListGenerationConflictError("paper report generation is already in progress")
                    await persist_proxy_decision(
                        conn,
                        tenant_id=tenant,
                        user_id=user,
                        paper_id=paper_id,
                        action="accept",
                        mutation_id=per_paper_key,
                        label_source="triage_manual",
                        proxy_idempotency_key=per_paper_key,
                        correlation_id=correlation_id,
                        created_at=now,
                    )
                    job_id = uuid4()
                    next_attempt_at = now + timedelta(minutes=index * 3)
                    persisted_job = await enqueue_selected_report(
                        conn, selection=selection, paper_id=paper_id,
                        tenant_id=tenant,
                        user_id=user,
                        job_type=REPORT_JOB_TYPE,
                        business_key=business_key,
                        idempotency_key=per_paper_key,
                        next_attempt_at=next_attempt_at,
                        correlation_id=correlation_id,
                        job_id=job_id,
                        conflict="touch",
                        returning="job_id",
                    )
                    if persisted_job is not None:
                        job_id = UUID(str(persisted_job["job_id"]))
                    await conn.execute(
                        """
                        INSERT INTO audit_log (
                            id, tenant_id, user_id, event_type, entity_type,
                            entity_id, reason, metadata, correlation_id
                        ) VALUES ($1,$2,$3,'daily_list_batch_selected','paper',$4,
                                 'daily_list_batch_generate',$5::jsonb,$6)
                        """,
                        uuid4(),
                        tenant,
                        user,
                        str(paper_id),
                        json.dumps(
                            {
                                "daily_list_id": str(list_id),
                                "pipeline_version": pipeline_version,
                                "idempotency_key": idempotency_key,
                            }
                        ),
                        correlation_id,
                    )
                    generated.append(
                        DailyListGeneratedPaper(paper_id=str(paper_id), job_id=str(job_id), title=title)
                    )
                await persist_user_decisions(conn, tenant, user, list_id, items, selected, now)
                skipped = await exclude_unselected(conn, tenant, user, list_id, items, selected)
                await conn.execute(
                    """INSERT INTO audit_log(
                           id, tenant_id, user_id, event_type, entity_type, entity_id,
                           reason, metadata, correlation_id
                       ) VALUES($1,$2,$3,'daily_list_manual_finalized','daily_list',$4,
                                'daily_list_batch_generate',$5::jsonb,$6)""",
                    uuid4(), tenant, user, str(list_id),
                    json.dumps({
                        "daily_list_id": str(list_id),
                        "idempotency_key": idempotency_key,
                        "pipeline_version": pipeline_version,
                        "format_id": str(selection.format_id) if selection.format_id else None,
                        "format_revision": selection.revision,
                        "selected_paper_ids": sorted(str(paper_id) for paper_id in selected),
                        "generated_count": len(generated),
                        "skipped_count": skipped,
                    }), correlation_id,
                )
        return DailyListGenerateResponse(
            generated_count=len(generated),
            skipped_count=skipped,
            generated_papers=generated,
        )

    async def _load_exact_replay(
        self, conn: Any, tenant: UUID, user: UUID, list_id: UUID,
        idempotency_key: str, paper_ids: list[UUID], by_paper: dict[UUID, Any],
        *, requested_pipeline=None, requested_format=None, requested_revision=None,
    ) -> DailyListGenerateResponse | None:
        """Mengembalikan hasil sukses yang sama tanpa membuat job atau debit ulang."""
        rows = await conn.fetch(
            """SELECT metadata->>'selected_paper_ids' AS selected_paper_ids,
                      metadata->>'pipeline_version' AS pipeline_version, metadata->>'format_id' AS format_id, metadata->>'format_revision' AS format_revision,
                      metadata->>'skipped_count' AS skipped_count
               FROM audit_log WHERE tenant_id=$1 AND user_id=$2
                 AND event_type='daily_list_manual_finalized' AND entity_type='daily_list'
                 AND entity_id=$3 AND metadata->>'idempotency_key'=$4""",
            tenant, user, str(list_id), idempotency_key,
        )
        replay_ids = {UUID(str(value)) for value in json.loads(rows[0]["selected_paper_ids"])} if rows else set()
        if not rows or replay_ids != set(paper_ids):
            return None
        recorded = rows[0]
        if requested_pipeline is not None and (recorded["pipeline_version"] != requested_pipeline or recorded["format_id"]):
            return None
        if requested_format is not None and (recorded["format_id"] != str(requested_format) or
                recorded["format_revision"] != str(requested_revision)):
            return None
        pipeline_version = str(rows[0]["pipeline_version"] or "")
        if not pipeline_version:
            return None
        custom_id = rows[0]["format_id"]
        generated = []
        for paper_id in paper_ids:
            row = by_paper[paper_id]
            job = await conn.fetchrow(
                """SELECT job_id FROM job_queue WHERE user_id=$1 AND job_type=$2
                   AND business_key=$3 AND idempotency_key=$4""",
                user, "custom_format_report" if custom_id else REPORT_JOB_TYPE,
                f"custom:{custom_id}:{paper_id}" if custom_id else f"report:{pipeline_version}:{paper_id}", f"{idempotency_key}:{paper_id}",
            )
            if job is None:
                return None
            generated.append(DailyListGeneratedPaper(
                paper_id=str(paper_id), job_id=str(job["job_id"]), title=str(row["title"] or ""),
            ))
        return DailyListGenerateResponse(
            generated_count=len(generated),
            skipped_count=int(rows[0]["skipped_count"] or 0), generated_papers=generated,
        )


__all__ = [
    "AsyncpgDailyListGenerationRepository",
    "ELIGIBLE_PAPER_STATUSES",
    "REPORT_JOB_TYPE",
    "UNSELECTED_EXCLUSION_REASON",
]
