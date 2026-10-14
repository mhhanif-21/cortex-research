"""Operasi tulis dan publikasi hasil ranking pada workflow daily discovery."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Sequence
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from compute_worker.domain.arxiv import RawCandidate
from compute_worker.domain.daily_discovery import (
    DailyDiscoveryResult,
    DiscoveryCandidate,
    DiscoveryTopicSlot,
)
from compute_worker.domain.job import Job
from compute_worker.repository.job_enqueue import enqueue_job
from compute_worker.service.daily_discovery_common import (
    DISCOVERY_ROUTE_VERSION,
    JAKARTA,
    MAX_DAILY_OFFERS,
    DailyDiscoveryStateError,
    _parse_authors,
)


class DailyDiscoveryPublicationMixin:
    """Menyimpan kandidat per slot dan mempublikasikan daftar harian secara idempoten."""

    _pool: Any

    async def store_slot_candidates(
        self,
        *,
        run_id: UUID,
        job: Job,
        slot: DiscoveryTopicSlot,
        mode: str,
        window_start: datetime,
        window_end: datetime,
        candidates: Sequence[RawCandidate],
        fallback_pointer_month: date | None,
    ) -> int:
        """Menyimpan kandidat yang belum dikecualikan dan memajukan pointer jendela fallback."""

        inserted = 0
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                if candidates:
                    excluded_set = await self._excluded_arxiv_ids(
                        connection, job, [candidate.arxiv_id for candidate in candidates]
                    )
                    pending = [c for c in candidates if c.arxiv_id not in excluded_set]
                    if pending:
                        result = await connection.execute(
                            """
                            INSERT INTO daily_discovery_candidates(
                              id,run_id,tenant_id,user_id,topic_slot_id,search_mode,window_start,window_end,
                              arxiv_id,source_revision,title,authors,abstract_en,source_url,published_at,search_rank
                            )
                            SELECT item.id,$1,$2,$3,$4,$5,$6,$7,
                                   item.arxiv_id,item.source_revision,item.title,item.authors::jsonb,
                                   item.abstract_en,item.source_url,item.published_at,item.search_rank
                            FROM unnest(
                              $8::uuid[],$9::text[],$10::text[],$11::text[],$12::text[],
                              $13::text[],$14::text[],$15::timestamptz[],$16::int[]
                            ) AS item(id,arxiv_id,source_revision,title,authors,abstract_en,source_url,published_at,search_rank)
                            ON CONFLICT(run_id,arxiv_id,source_revision) DO NOTHING
                            """,
                            run_id, job.tenant_id, job.user_id, slot.id, mode, window_start,
                            window_end,
                            [uuid4() for _ in pending],
                            [c.arxiv_id for c in pending],
                            [c.revision for c in pending],
                            [c.title for c in pending],
                            [json.dumps(c.authors) for c in pending],
                            [c.abstract for c in pending],
                            [c.source_url for c in pending],
                            [c.published_at for c in pending],
                            [c.search_rank for c in pending],
                        )
                        inserted = int(result.split()[-1])
                # Pointer tetap dipersist saat jendela kosong agar fallback tidak diulang.
                if fallback_pointer_month is not None:
                    await connection.execute(
                        """UPDATE topic_slots SET historical_pointer_month=$1,updated_at=now(),version=version+1
                           WHERE id=$2 AND tenant_id=$3 AND user_id=$4""",
                        fallback_pointer_month, slot.id, job.tenant_id, job.user_id,
                    )
        return inserted

    async def filter_excluded(
        self, *, job: Job, candidates: Sequence[DiscoveryCandidate]
    ) -> list[DiscoveryCandidate]:
        """Menyaring kandidat yang sudah tercatat pada exclusions saat peringkat ulang."""

        if not candidates:
            return []
        async with self._pool.acquire() as connection:
            excluded_set = await self._excluded_arxiv_ids(
                connection, job, [candidate.arxiv_id for candidate in candidates]
            )
        return [candidate for candidate in candidates if candidate.arxiv_id not in excluded_set]

    @staticmethod
    async def _excluded_arxiv_ids(connection: Any, job: Job, arxiv_ids: Sequence[str]) -> set[str]:
        """Membaca arxiv_id yang sudah masuk exclusions permanen milik pengguna."""

        unique_ids = list(dict.fromkeys(arxiv_ids))
        if not unique_ids:
            return set()
        rows = await connection.fetch(
            """
            SELECT DISTINCT paper.arxiv_id FROM exclusions exclusion
            JOIN papers paper ON paper.id=exclusion.paper_id
            WHERE exclusion.tenant_id=$1 AND exclusion.user_id=$2
              AND paper.tenant_id=$1 AND paper.user_id=$2
              AND paper.arxiv_id = ANY($3)
            """,
            job.tenant_id, job.user_id, unique_ids,
        )
        return {str(row["arxiv_id"]) for row in rows}

    async def mark_fetched_and_enqueue_ranking(self, *, run_id: UUID, job: Job, local_date: date) -> None:
        """Menandai run penemuan selesai fetch dan mengantre job perankingan."""
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    """UPDATE daily_discovery_runs SET status='fetched',updated_at=now(),version=version+1
                       WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND status='fetching'""",
                    run_id, job.tenant_id, job.user_id,
                )
                key = f"daily-discovery:{local_date.isoformat()}"
                await enqueue_job(
                    connection,
                    tenant_id=job.tenant_id,
                    user_id=job.user_id,
                    job_type="rank_candidates",
                    business_key=key,
                    payload_ref=f"postgres://daily-discovery/{run_id}",
                    correlation_id=job.correlation_id,
                    conflict="nothing",
                )

    async def publish_ranked(
        self,
        *,
        run_id: UUID,
        job: Job,
        local_date: date,
        candidates: Sequence[DiscoveryCandidate],
    ) -> DailyDiscoveryResult:
        """Mempublikasikan kandidat teratas sambil memeriksa ulang exclusion dan melanjutkan peringkat berikutnya."""

        async with self._pool.acquire() as connection:
            async with connection.transaction():
                run = await connection.fetchrow(
                    """SELECT status FROM daily_discovery_runs WHERE id=$1 AND tenant_id=$2 AND user_id=$3 FOR UPDATE""",
                    run_id, job.tenant_id, job.user_id,
                )
                if run is None:
                    raise DailyDiscoveryStateError("daily discovery run is outside job scope")
                existing = await connection.fetchrow(
                    """SELECT id FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3 FOR UPDATE""",
                    job.tenant_id, job.user_id, local_date,
                )
                if existing is not None:
                    await connection.execute(
                        "UPDATE daily_discovery_runs SET status='ranked',updated_at=now(),version=version+1 WHERE id=$1",
                        run_id,
                    )
                    count = await connection.fetchval("SELECT count(*) FROM daily_list_items WHERE daily_list_id=$1", existing["id"])
                    return DailyDiscoveryResult(local_date=local_date, selected_count=int(count), already_completed=True)

                # Pemeriksaan ulang di dalam transaksi menutup celah exclusion setelah peringkat selesai.
                excluded_set = await self._excluded_arxiv_ids(
                    connection, job, [candidate.arxiv_id for candidate in candidates]
                )
                selected = [
                    candidate for candidate in candidates if candidate.arxiv_id not in excluded_set
                ][:MAX_DAILY_OFFERS]

                daily_list_id = uuid4()
                translated_map: dict[str, tuple[str | None, str]] = {}
                try:
                    from compute_worker.domain.translation import TranslationBatchItem
                    from compute_worker.integration.azure_translator_adapter import adapter_from_environment
                    from compute_worker.service.translation_batching import chunk_translation_items
                    adapter = adapter_from_environment()
                    max_characters = int(adapter.max_characters)
                    max_requests = max(1, int(adapter.max_requests))
                    translation_items = [
                        TranslationBatchItem(
                            arxiv_id=c.arxiv_id,
                            revision=c.source_revision,
                            title=c.title,
                            abstract_en=c.abstract_en,
                            source_url=c.source_url,
                            source_hash=f"sha256:{hashlib.sha256(c.abstract_en.encode('utf-8')).hexdigest()}",
                            status="translation_pending",
                        )
                        for c in selected
                    ]
                    translatable: list[TranslationBatchItem] = []
                    for item in translation_items:
                        if len(item.abstract_en) > max_characters:
                            # Abstrak tunggal di atas batas langsung ditandai degradasi.
                            translated_map[item.arxiv_id] = (None, "translation_unavailable")
                        else:
                            translatable.append(item)
                    chunks = chunk_translation_items(translatable, max_characters=max_characters)
                    for chunk in chunks[:max_requests]:
                        batch_res = await adapter.translate_batch(chunk)
                        for ti in batch_res.items:
                            translated_map[ti.arxiv_id] = (ti.abstract_id, ti.status)
                except Exception as exc:
                    import logging
                    logging.getLogger(__name__).warning(
                        "Inline translation failed for daily-list %s, will retry via translation_batch job: %s",
                        daily_list_id, exc,
                    )

                available_at = datetime.now(timezone.utc)
                expires_at = available_at + timedelta(hours=24)
                await connection.execute(
                    """INSERT INTO daily_lists(id,tenant_id,user_id,local_date,status,available_at,expires_at)
                       VALUES($1,$2,$3,$4,$5,$6,$7)""",
                    daily_list_id, job.tenant_id, job.user_id, local_date,
                    "active" if selected else "empty_success", available_at, expires_at,
                )
                item_rows: list[tuple] = []
                audit_rows: list[tuple] = []
                for rank, candidate in enumerate(selected, start=1):
                    abstract_id, tr_status = translated_map.get(
                        candidate.arxiv_id, (None, "translation_pending")
                    )
                    paper = await connection.fetchrow(
                        """
                        INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,
                                           abstract_id,translation_status,published_at,status,abstract_hash)
                        VALUES($1,$2,$3,$4,$5,$6,$7::jsonb,$8,$9,$10,$11,'offered',$12)
                        ON CONFLICT(tenant_id,arxiv_id,source_revision) DO UPDATE
                        SET abstract_id=COALESCE(EXCLUDED.abstract_id, papers.abstract_id),
                            translation_status=COALESCE(EXCLUDED.translation_status, papers.translation_status),
                            updated_at=papers.updated_at
                        RETURNING id,tenant_id,user_id
                        """,
                        uuid4(), job.tenant_id, job.user_id, candidate.arxiv_id, candidate.source_revision,
                        candidate.title, json.dumps(list(_parse_authors(candidate.authors))), candidate.abstract_en,
                        abstract_id, tr_status, candidate.published_at,
                        f"sha256:{hashlib.sha256(candidate.abstract_en.encode('utf-8')).hexdigest()}",
                    )
                    if paper is None or paper["tenant_id"] != job.tenant_id or paper["user_id"] != job.user_id:
                        raise DailyDiscoveryStateError("canonical paper belongs to another user scope")
                    item_rows.append(
                        (uuid4(), job.tenant_id, job.user_id, daily_list_id, paper["id"],
                         candidate.topic_slot_id, rank)
                    )
                    audit_rows.append(
                        (uuid4(), job.tenant_id, job.user_id, str(paper["id"]), json.dumps({
                            "route": "daily.ranking", "route_version": DISCOVERY_ROUTE_VERSION,
                            "topic_slot_id": str(candidate.topic_slot_id), "search_mode": candidate.search_mode,
                            "source_rank": candidate.search_rank,
                        }), job.correlation_id)
                    )
                if item_rows:
                    await connection.executemany(
                        """INSERT INTO daily_list_items(id,tenant_id,user_id,daily_list_id,paper_id,topic_slot_id,rank,offered_at,triage_state)
                           VALUES($1,$2,$3,$4,$5,$6,$7,now(),'offered')""",
                        item_rows,
                    )
                    await connection.executemany(
                        """INSERT INTO audit_log(id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id)
                           VALUES($1,$2,$3,'daily_rank_selected','paper',$4,'ranked from original English abstract',$5::jsonb,$6)""",
                        audit_rows,
                    )
                # Always enqueue a translation_batch job when papers are selected so that:
                #  1. Any papers that failed inline translation are retried.
                #  2. The daily_list_ready notification is sent by the handler AFTER
                #     abstracts are confirmed ready, not before (Bug #3/#9 fix).
                if selected:
                    await enqueue_job(
                        connection,
                        tenant_id=job.tenant_id,
                        user_id=job.user_id,
                        job_type="translation_batch",
                        business_key=f"daily-list:{daily_list_id}",
                        idempotency_key="initial",
                        payload_ref=f"postgres://daily-lists/{daily_list_id}",
                        correlation_id=job.correlation_id,
                        conflict="nothing",
                    )
                    # NOTE: daily_list_ready notification is now sent by TranslationJobHandler
                    # after it finishes updating abstract_ids, ensuring users only see
                    # translated abstracts when they open the notification.

                await connection.execute(
                    """UPDATE daily_discovery_runs SET status='ranked',updated_at=now(),version=version+1 WHERE id=$1""",
                    run_id,
                )
                settings_row = await connection.fetchrow(
                    "SELECT timezone, fetch_time FROM user_settings WHERE tenant_id = $1 AND user_id = $2",
                    job.tenant_id, job.user_id,
                )
                tz = ZoneInfo(settings_row["timezone"]) if settings_row and settings_row["timezone"] else JAKARTA
                fetch_time = settings_row["fetch_time"] if settings_row and settings_row["fetch_time"] is not None else time(6, 0)
                tomorrow_date = local_date + timedelta(days=1)
                tomorrow_fetch_utc = datetime.combine(tomorrow_date, fetch_time, tzinfo=tz).astimezone(timezone.utc)
                await enqueue_job(
                    connection,
                    tenant_id=job.tenant_id,
                    user_id=job.user_id,
                    job_type="daily_fetch",
                    business_key=f"daily_fetch:{tomorrow_date.isoformat()}",
                    payload_ref=f"postgres://daily_fetch/{tomorrow_date.isoformat()}",
                    next_attempt_at=tomorrow_fetch_utc,
                    correlation_id=job.correlation_id,
                    conflict="reschedule",
                )
                inactivity_utc = expires_at
                await enqueue_job(
                    connection,
                    tenant_id=job.tenant_id,
                    user_id=job.user_id,
                    job_type="inactivity_autonomous_generation",
                    business_key=f"inactivity_autonomous_generation:{tomorrow_date.isoformat()}",
                    payload_ref=f"postgres://inactivity_autonomous_generation/{tomorrow_date.isoformat()}",
                    next_attempt_at=inactivity_utc,
                    correlation_id=job.correlation_id,
                    conflict="reschedule",
                )
                return DailyDiscoveryResult(local_date=local_date, selected_count=len(selected))
