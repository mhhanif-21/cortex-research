"""Adapter asyncpg generate batch daftar harian beserta exclusion sisa paper."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from contracts.api.v1.daily_generation import DailyListGenerateResponse, DailyListGeneratedPaper
from core_service.domain.daily_list_generation import (
    DailyListGenerationConflictError,
    DailyListGenerationRepository,
    DailyListNotFoundError,
    DailyListUnknownPaperError,
)
from core_service.domain.job_queue_enqueue import enqueue_job
from core_service.domain.report_format_settings import resolve_pipeline_version


DAILY_LIST_GENERATION_CAPABILITY = "daily-list-report-generation"
REPORT_JOB_TYPE = "report_generation_v2"
PROXY_JOB_TYPE = "triage.proxy_interest_score"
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
    ) -> DailyListGenerateResponse:
        """Memvalidasi pilihan pengguna, menjadwalkan laporan, dan mengecualikan sisanya."""

        tenant, user = UUID(tenant_id), UUID(user_id)
        now = datetime.now(timezone.utc)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                # Kunci per pengguna mencegah balapan dengan triase dan generate ganda.
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                    f"daily-list-generation:{user_id}",
                )
                daily_list = await conn.fetchrow(
                    """
                    SELECT id FROM daily_lists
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
                pipeline_version = await resolve_pipeline_version(conn, tenant, user, pipeline_version)
                selected = set(paper_ids)
                generated: list[DailyListGeneratedPaper] = []
                for index, paper_id in enumerate(paper_ids):
                    row = by_paper[paper_id]
                    title = str(row["title"] or "")
                    business_key = f"report:{pipeline_version}:{paper_id}"
                    per_paper_key = f"{idempotency_key}:{paper_id}"
                    existing = await conn.fetchrow(
                        """
                        SELECT job_id FROM job_queue
                        WHERE user_id=$1 AND job_type=$2 AND business_key=$3 AND idempotency_key=$4
                        """,
                        user,
                        REPORT_JOB_TYPE,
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
                        REPORT_JOB_TYPE,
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
                    decision = await conn.fetchrow(
                        """
                        INSERT INTO triage_decisions (
                            id, tenant_id, user_id, paper_id, action,
                            interest_score, score_source, client_mutation_id
                        ) VALUES ($1,$2,$3,$4,'accept',NULL,'llm_proxy',$5)
                        ON CONFLICT(user_id, client_mutation_id) DO NOTHING
                        RETURNING id
                        """,
                        uuid4(),
                        tenant,
                        user,
                        paper_id,
                        per_paper_key,
                    )
                    if decision is not None:
                        decision_id = UUID(str(decision["id"]))
                        await conn.execute(
                            """
                            INSERT INTO training_examples (
                                id, tenant_id, user_id, paper_revision_id, interest_score,
                                label_source, label_definition_version, created_at, updated_at
                            ) VALUES ($1,$2,$3,$4,NULL,'triage_manual','f134-t05',$5,$5)
                            """,
                            uuid4(),
                            tenant,
                            user,
                            str(paper_id),
                            now,
                        )
                        await enqueue_job(
                            conn,
                            tenant_id=tenant,
                            user_id=user,
                            job_type=PROXY_JOB_TYPE,
                            business_key=f"triage-score:{decision_id}",
                            idempotency_key=per_paper_key,
                            payload_ref=json.dumps(
                                {"decision_id": str(decision_id), "score_range": [7, 10]}
                            ),
                            contract_version="1.0",
                            correlation_id=correlation_id,
                            conflict="nothing",
                        )
                    job_id = uuid4()
                    next_attempt_at = now + timedelta(minutes=index * 3)
                    await enqueue_job(
                        conn,
                        tenant_id=tenant,
                        user_id=user,
                        job_type=REPORT_JOB_TYPE,
                        business_key=business_key,
                        idempotency_key=per_paper_key,
                        next_attempt_at=next_attempt_at,
                        correlation_id=correlation_id,
                        job_id=job_id,
                        conflict="touch",
                    )
                    await conn.execute(
                        """
                        INSERT INTO quota_usage_log (
                            id, tenant_id, user_id, capability, provider,
                            period_start, units, correlation_id
                        ) VALUES ($1,$2,$3,$4,'gemini',CURRENT_DATE,1,$5)
                        """,
                        uuid4(),
                        tenant,
                        user,
                        DAILY_LIST_GENERATION_CAPABILITY,
                        correlation_id,
                    )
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
                await conn.execute(
                    """
                    UPDATE daily_list_items SET triage_state='selected', updated_at=now()
                    WHERE daily_list_id=$1 AND tenant_id=$2 AND user_id=$3 AND paper_id = ANY($4::uuid[])
                    """,
                    list_id,
                    tenant,
                    user,
                    list(selected),
                )
                skipped = await self._exclude_unselected(conn, tenant, user, list_id, items, selected)
        return DailyListGenerateResponse(
            generated_count=len(generated),
            skipped_count=skipped,
            generated_papers=generated,
        )

    async def _exclude_unselected(
        self,
        conn: Any,
        tenant: UUID,
        user: UUID,
        list_id: UUID,
        items: list[Any],
        selected: set[UUID],
    ) -> int:
        """Menulis exclusion permanen untuk sisa paper yang tidak dipilih pengguna."""

        skipped = 0
        for row in items:
            paper_id = UUID(str(row["paper_id"]))
            if paper_id in selected or str(row["status"]) not in EXCLUDABLE_PAPER_STATUSES:
                continue
            has_decision = await conn.fetchval(
                """
                SELECT EXISTS(
                    SELECT 1 FROM triage_decisions
                    WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3
                )
                """,
                tenant,
                user,
                paper_id,
            )
            if has_decision:
                continue
            result = await conn.execute(
                """
                INSERT INTO exclusions (id, tenant_id, user_id, paper_id, reason)
                VALUES ($1,$2,$3,$4,$5)
                ON CONFLICT(user_id, paper_id) DO NOTHING
                """,
                uuid4(),
                tenant,
                user,
                paper_id,
                UNSELECTED_EXCLUSION_REASON,
            )
            if result.endswith("1"):
                skipped += 1
                await conn.execute(
                    """
                    UPDATE daily_list_items SET triage_state='skipped', updated_at=now()
                    WHERE daily_list_id=$1 AND tenant_id=$2 AND user_id=$3 AND paper_id=$4
                    """,
                    list_id,
                    tenant,
                    user,
                    paper_id,
                )
        return skipped


__all__ = [
    "AsyncpgDailyListGenerationRepository",
    "DAILY_LIST_GENERATION_CAPABILITY",
    "ELIGIBLE_PAPER_STATUSES",
    "REPORT_JOB_TYPE",
    "UNSELECTED_EXCLUSION_REASON",
]
