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
from compute_worker.service.daily_discovery_common import (
    DISCOVERY_ROUTE_VERSION,
    JAKARTA,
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
        inserted = 0
        if not candidates:
            return 0
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                candidate_ids = [c.arxiv_id for c in candidates]
                excluded_rows = await connection.fetch(
                    """
                    SELECT DISTINCT paper.arxiv_id FROM exclusions exclusion
                    JOIN papers paper ON paper.id=exclusion.paper_id
                    WHERE exclusion.tenant_id=$1 AND exclusion.user_id=$2
                      AND paper.tenant_id=$1 AND paper.user_id=$2
                      AND paper.arxiv_id = ANY($3)
                    """,
                    job.tenant_id, job.user_id, candidate_ids,
                )
                excluded_set = {r["arxiv_id"] for r in excluded_rows}

                for candidate in candidates:
                    if candidate.arxiv_id in excluded_set:
                        continue
                    result = await connection.execute(
                        """
                        INSERT INTO daily_discovery_candidates(
                          id,run_id,tenant_id,user_id,topic_slot_id,search_mode,window_start,window_end,
                          arxiv_id,source_revision,title,authors,abstract_en,source_url,published_at,search_rank
                        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12::jsonb,$13,$14,$15,$16)
                        ON CONFLICT(run_id,arxiv_id,source_revision) DO NOTHING
                        """,
                        uuid4(), run_id, job.tenant_id, job.user_id, slot.id, mode, window_start,
                        window_end, candidate.arxiv_id, candidate.revision, candidate.title,
                        json.dumps(candidate.authors), candidate.abstract, candidate.source_url,
                        candidate.published_at, candidate.search_rank,
                    )
                    inserted += int(result.endswith("1"))
                if fallback_pointer_month is not None:
                    await connection.execute(
                        """UPDATE topic_slots SET historical_pointer_month=$1,updated_at=now(),version=version+1
                           WHERE id=$2 AND tenant_id=$3 AND user_id=$4""",
                        fallback_pointer_month, slot.id, job.tenant_id, job.user_id,
                    )
        return inserted

    async def mark_fetched_and_enqueue_ranking(self, *, run_id: UUID, job: Job, local_date: date) -> None:
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    """UPDATE daily_discovery_runs SET status='fetched',updated_at=now(),version=version+1
                       WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND status='fetching'""",
                    run_id, job.tenant_id, job.user_id,
                )
                key = f"daily-discovery:{local_date.isoformat()}"
                await connection.execute(
                    """
                    INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,
                                          payload_ref,contract_version,status,correlation_id)
                    VALUES($1,$2,$3,'rank_candidates',$4,'v1',$5,'core.v1','queued',$6)
                    ON CONFLICT(user_id,job_type,business_key,idempotency_key) DO NOTHING
                    """,
                    uuid4(), job.tenant_id, job.user_id, key, f"postgres://daily-discovery/{run_id}",
                    job.correlation_id,
                )

    async def publish_ranked(
        self,
        *,
        run_id: UUID,
        job: Job,
        local_date: date,
        selected: Sequence[DiscoveryCandidate],
    ) -> DailyDiscoveryResult:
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

                daily_list_id = uuid4()
                await connection.execute(
                    """INSERT INTO daily_lists(id,tenant_id,user_id,local_date,status)
                       VALUES($1,$2,$3,$4,$5)""",
                    daily_list_id, job.tenant_id, job.user_id, local_date,
                    "active" if selected else "empty_success",
                )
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
                    await connection.execute(
                        """INSERT INTO daily_list_items(id,tenant_id,user_id,daily_list_id,paper_id,topic_slot_id,rank,offered_at,triage_state)
                           VALUES($1,$2,$3,$4,$5,$6,$7,now(),'offered')""",
                        uuid4(), job.tenant_id, job.user_id, daily_list_id, paper["id"], candidate.topic_slot_id, rank,
                    )
                    await connection.execute(
                        """INSERT INTO audit_log(id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id)
                           VALUES($1,$2,$3,'daily_rank_selected','paper',$4,'ranked from original English abstract',$5::jsonb,$6)""",
                        uuid4(), job.tenant_id, job.user_id, str(paper["id"]), json.dumps({
                            "route": "daily.ranking", "route_version": DISCOVERY_ROUTE_VERSION,
                            "topic_slot_id": str(candidate.topic_slot_id), "search_mode": candidate.search_mode,
                            "source_rank": candidate.search_rank,
                        }), job.correlation_id,
                    )
                # Always enqueue a translation_batch job when papers are selected so that:
                #  1. Any papers that failed inline translation are retried.
                #  2. The daily_list_ready notification is sent by the handler AFTER
                #     abstracts are confirmed ready, not before (Bug #3/#9 fix).
                if selected:
                    await connection.execute(
                        """INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,payload_ref,contract_version,status,correlation_id)
                           VALUES($1,$2,$3,'translation_batch',$4,'initial',$5,'core.v1','queued',$6)
                           ON CONFLICT(user_id,job_type,business_key,idempotency_key) DO NOTHING""",
                        uuid4(), job.tenant_id, job.user_id, f"daily-list:{daily_list_id}",
                        f"postgres://daily-lists/{daily_list_id}", job.correlation_id,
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
                await connection.execute(
                    """
                    INSERT INTO job_queue (
                        job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
                        payload_ref, contract_version, status, priority, next_attempt_at,
                        correlation_id, created_at, updated_at, version
                    ) VALUES (
                        $1, $2, $3, 'daily_fetch', $4, 'v1',
                        $5, 'core.v1', 'queued', 0, $6,
                        $7, now(), now(), 1
                    )
                    ON CONFLICT (user_id, job_type, business_key, idempotency_key)
                    DO UPDATE SET
                        next_attempt_at = EXCLUDED.next_attempt_at,
                        updated_at = now(),
                        version = job_queue.version + 1
                    WHERE job_queue.status = 'queued'
                    """,
                    uuid4(),
                    job.tenant_id,
                    job.user_id,
                    f"daily_fetch:{tomorrow_date.isoformat()}",
                    f"postgres://daily_fetch/{tomorrow_date.isoformat()}",
                    tomorrow_fetch_utc,
                    job.correlation_id,
                )
                inactivity_utc = tomorrow_fetch_utc - timedelta(minutes=15)
                await connection.execute(
                    """
                    INSERT INTO job_queue (
                        job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
                        payload_ref, contract_version, status, priority, next_attempt_at,
                        correlation_id, created_at, updated_at, version
                    ) VALUES (
                        $1, $2, $3, 'inactivity_autonomous_generation', $4, 'v1',
                        $5, 'core.v1', 'queued', 0, $6,
                        $7, now(), now(), 1
                    )
                    ON CONFLICT (user_id, job_type, business_key, idempotency_key)
                    DO UPDATE SET
                        next_attempt_at = EXCLUDED.next_attempt_at,
                        updated_at = now(),
                        version = job_queue.version + 1
                    WHERE job_queue.status = 'queued'
                    """,
                    uuid4(),
                    job.tenant_id,
                    job.user_id,
                    f"inactivity_autonomous_generation:{tomorrow_date.isoformat()}",
                    f"postgres://inactivity_autonomous_generation/{tomorrow_date.isoformat()}",
                    inactivity_utc,
                    job.correlation_id,
                )
                return DailyDiscoveryResult(local_date=local_date, selected_count=len(selected))
