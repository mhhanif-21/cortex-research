"""Production daily-fetch and ranking orchestration backed only by PostgreSQL."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Protocol, Sequence
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from compute_worker.domain.arxiv import ArxivPort, RawCandidate
from compute_worker.domain.arxiv_policy import ALLOWED_CATEGORIES, build_search_plan, execute_search
from compute_worker.domain.daily_discovery import (
    DailyDiscoveryResult,
    DiscoveryCandidate,
    DiscoveryTopicSlot,
)
from compute_worker.domain.job import Job


JAKARTA = ZoneInfo("Asia/Jakarta")
MAX_FALLBACK_WINDOWS = 24
MAX_DAILY_OFFERS = 10
DISCOVERY_ROUTE_VERSION = "daily-discovery.v1"
DEFAULT_RESEARCH_GOAL = "Memantau perkembangan Artificial Intelligence, Machine Learning, dan implementasinya."

_CATEGORY_KEYS: dict[str, str] = {
    # Direct canonical keys
    **{k.casefold(): k for k in ALLOWED_CATEGORIES},
    # Human display names from canonical categories (e.g. "Natural Language Processing" -> "nlp")
    **{cat.owner_name.strip().casefold(): k for k, cat in ALLOWED_CATEGORIES.items()},
    # Subtopic aliases mapping to canonical arXiv categories
    "rag": "information-retrieval",
    "graph-rag": "information-retrieval",
    "agentic ai": "ai",
    "knowledge graphs": "ai",
    "explainable ai": "ai",
    "federated learning": "machine-learning",
    "transfer learning": "machine-learning",
    "fine-tuning": "machine-learning",
    "system design": "ai",
    "ai safety": "ai",
    "ai evaluation": "ai",
    "llm": "nlp",
    "large language models": "nlp",
}


def _parse_authors(raw: object) -> tuple[str, ...]:
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, (list, tuple)):
                raw = parsed
            else:
                return (raw.strip(),) if raw.strip() else ()
        except Exception:
            return (raw.strip(),) if raw.strip() else ()
    if isinstance(raw, (list, tuple)):
        items = [str(x).strip() for x in raw if str(x).strip()]
        if len(items) > 3 and items[0] == "[" and ('"' in items or "'" in items):
            try:
                parsed = json.loads("".join(items))
                if isinstance(parsed, (list, tuple)):
                    return tuple(str(x).strip() for x in parsed if str(x).strip())
            except Exception:
                pass
        return tuple(items)
    return ()


class DailyDiscoveryStateError(RuntimeError):
    """A durable discovery state is missing or belongs to another scope."""


class DailyRankingPort(Protocol):
    async def rank(
        self, *, job: Job, research_goal: str, candidates: Sequence[DiscoveryCandidate]
    ) -> tuple[str, ...]:
        """Return a complete stable ordering of canonical candidate IDs."""


class AsyncpgDailyDiscoveryRepository:
    """All durable reads/writes for the two-job daily discovery workflow."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def get_or_create_run(self, job: Job, local_date: date) -> tuple[UUID, str]:
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                row = await connection.fetchrow(
                    """
                    INSERT INTO daily_discovery_runs(id,tenant_id,user_id,local_date,status,correlation_id)
                    VALUES($1,$2,$3,$4,'fetching',$5)
                    ON CONFLICT(tenant_id,user_id,local_date) DO UPDATE
                    SET updated_at=daily_discovery_runs.updated_at
                    RETURNING id,status
                    """,
                    uuid4(), job.tenant_id, job.user_id, local_date, job.correlation_id,
                )
                return UUID(str(row["id"])), str(row["status"])

    async def discovery_context(self, job: Job) -> tuple[list[DiscoveryTopicSlot], str]:
        slots = await self._pool.fetch(
            """
            SELECT slot.id, category.name AS category_name, slot.rank, slot.historical_pointer_month
            FROM topic_slots slot JOIN categories category ON category.id=slot.category_id
            WHERE slot.tenant_id=$1 AND slot.user_id=$2 AND slot.is_active=true
              AND category.tenant_id=$1 AND category.user_id=$2 AND category.archived_at IS NULL
            ORDER BY slot.rank,slot.id
            LIMIT 10
            """,
            job.tenant_id, job.user_id,
        )
        if not slots:
            default_categories = [
                "Agentic AI",
                "Machine Learning",
                "Natural Language Processing",
                "Computer Vision",
                "RAG",
            ]
            async with self._pool.acquire() as connection:
                async with connection.transaction():
                    for rank, name in enumerate(default_categories, start=1):
                        cat_id = uuid4()
                        row = await connection.fetchrow(
                            """INSERT INTO categories(id, tenant_id, user_id, name, created_at, updated_at, version)
                               VALUES($1, $2, $3, $4, now(), now(), 1)
                               ON CONFLICT (tenant_id, user_id, name) DO UPDATE SET updated_at=categories.updated_at
                               RETURNING id""",
                            cat_id, job.tenant_id, job.user_id, name,
                        )
                        final_cat_id = row["id"] if row else cat_id
                        slot_id = uuid4()
                        await connection.execute(
                            """INSERT INTO topic_slots(id, tenant_id, user_id, category_id, rank, is_active, created_at, updated_at, version)
                               VALUES($1, $2, $3, $4, $5, true, now(), now(), 1)
                               ON CONFLICT (tenant_id, user_id, category_id) DO NOTHING""",
                            slot_id, job.tenant_id, job.user_id, final_cat_id, rank,
                        )
            slots = await self._pool.fetch(
                """
                SELECT slot.id, category.name AS category_name, slot.rank, slot.historical_pointer_month
                FROM topic_slots slot JOIN categories category ON category.id=slot.category_id
                WHERE slot.tenant_id=$1 AND slot.user_id=$2 AND slot.is_active=true
                  AND category.tenant_id=$1 AND category.user_id=$2 AND category.archived_at IS NULL
                ORDER BY slot.rank,slot.id
                LIMIT 10
                """,
                job.tenant_id, job.user_id,
            )
        goal = await self._pool.fetchval(
            """SELECT goal_text FROM research_goals
               WHERE tenant_id=$1 AND user_id=$2 AND effective_to IS NULL
               ORDER BY effective_from DESC,id DESC LIMIT 1""",
            job.tenant_id, job.user_id,
        )
        if not goal or not str(goal).strip():
            goal = DEFAULT_RESEARCH_GOAL
        return [
            DiscoveryTopicSlot(
                id=UUID(str(row["id"])), category_name=str(row["category_name"]),
                rank=int(row["rank"]), fallback_pointer_month=row["historical_pointer_month"],
            )
            for row in slots
        ], str(goal)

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
                    VALUES($1,$2,$3,'rank_candidates',$4,'v1',$5,'f134.v1','queued',$6)
                    ON CONFLICT(user_id,job_type,business_key,idempotency_key) DO NOTHING
                    """,
                    uuid4(), job.tenant_id, job.user_id, key, f"postgres://daily-discovery/{run_id}",
                    job.correlation_id,
                )

    async def candidates_for_ranking(self, *, job: Job, local_date: date) -> tuple[UUID, str, list[DiscoveryCandidate], str]:
        row = await self._pool.fetchrow(
            """SELECT id,status FROM daily_discovery_runs
               WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3""",
            job.tenant_id, job.user_id, local_date,
        )
        if row is None:
            raise DailyDiscoveryStateError("daily discovery run does not exist")
        slots, goal = await self.discovery_context(job)
        rank_by_slot = {slot.id: slot.rank for slot in slots}
        rows = await self._pool.fetch(
            """SELECT id,topic_slot_id,search_mode,window_start,window_end,arxiv_id,source_revision,title,
                      authors,abstract_en,source_url,published_at,search_rank
               FROM daily_discovery_candidates
               WHERE run_id=$1 AND tenant_id=$2 AND user_id=$3
               ORDER BY topic_slot_id,search_rank,id""",
            row["id"], job.tenant_id, job.user_id,
        )
        candidates = [
            DiscoveryCandidate(
                id=UUID(str(item["id"])), topic_slot_id=UUID(str(item["topic_slot_id"])),
                topic_rank=rank_by_slot[UUID(str(item["topic_slot_id"]))], search_mode=str(item["search_mode"]),
                window_start=item["window_start"], window_end=item["window_end"],
                arxiv_id=str(item["arxiv_id"]), source_revision=str(item["source_revision"]),
                title=str(item["title"]), authors=_parse_authors(item["authors"]),
                abstract_en=str(item["abstract_en"]), source_url=str(item["source_url"]),
                published_at=item["published_at"], search_rank=int(item["search_rank"]),
            )
            for item in rows
        ]
        return UUID(str(row["id"])), str(row["status"]), candidates, goal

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
                translated_map: dict[str, tuple[str, str]] = {}
                try:
                    from compute_worker.domain.translation import TranslationBatchItem
                    from compute_worker.integration.azure_translator_adapter import adapter_from_environment
                    adapter = adapter_from_environment()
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
                    batch_res = await adapter.translate_batch(translation_items)
                    for ti in batch_res.items:
                        if ti.abstract_id:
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
                           VALUES($1,$2,$3,'translation_batch',$4,'initial',$5,'f134.v1','queued',$6)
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
                        $5, 'f134.v1', 'queued', 0, $6,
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
                        $5, 'f134.v1', 'queued', 0, $6,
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


class DailyDiscoveryService:
    """Separates Arxiv retrieval from the durable, idempotent ranking publication."""

    def __init__(self, *, repository: AsyncpgDailyDiscoveryRepository, arxiv: ArxivPort, ranker: DailyRankingPort) -> None:
        self._repository = repository
        self._arxiv = arxiv
        self._ranker = ranker

    @staticmethod
    def local_date(now: datetime | None = None) -> date:
        value = now or datetime.now(timezone.utc)
        if value.tzinfo is None:
            raise ValueError("daily discovery clock must be timezone-aware")
        return value.astimezone(JAKARTA).date()

    async def fetch(self, job: Job, *, now: datetime | None = None) -> DailyDiscoveryResult:
        local_date = self.local_date(now)
        run_id, status = await self._repository.get_or_create_run(job, local_date)
        if status in {"fetched", "ranked"}:
            return DailyDiscoveryResult(local_date=local_date, selected_count=0, already_completed=True)
        slots, _ = await self._repository.discovery_context(job)
        utc_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        local_day_start = datetime.combine(local_date, time.min, tzinfo=JAKARTA).astimezone(timezone.utc)
        for slot in slots:
            category_key = _CATEGORY_KEYS.get(slot.category_name.strip().casefold())
            if category_key is None or category_key not in ALLOWED_CATEGORIES:
                raise DailyDiscoveryStateError("active topic has no approved Arxiv category mapping")
            current = await self._search(category_key, slot.category_name, local_day_start, utc_now)
            inserted = await self._repository.store_slot_candidates(
                run_id=run_id, job=job, slot=slot, mode="current_day", window_start=local_day_start,
                window_end=utc_now, candidates=current, fallback_pointer_month=None,
            )
            if inserted:
                continue
            pointer = slot.fallback_pointer_month or utc_now.date().replace(day=1)
            for _ in range(MAX_FALLBACK_WINDOWS):
                end_month = pointer.replace(day=1)
                start_month = (end_month - timedelta(days=1)).replace(day=1)
                start = datetime.combine(start_month, datetime.min.time(), tzinfo=timezone.utc)
                end = datetime.combine(end_month, datetime.min.time(), tzinfo=timezone.utc)
                fallback = await self._search(category_key, slot.category_name, start, end)
                inserted = await self._repository.store_slot_candidates(
                    run_id=run_id, job=job, slot=slot, mode="fallback", window_start=start,
                    window_end=end, candidates=fallback, fallback_pointer_month=start_month,
                )
                pointer = start_month
                if inserted:
                    break
        await self._repository.mark_fetched_and_enqueue_ranking(run_id=run_id, job=job, local_date=local_date)
        return DailyDiscoveryResult(local_date=local_date, selected_count=0)

    async def rank(self, job: Job, *, now: datetime | None = None) -> DailyDiscoveryResult:
        local_date = self.local_date(now)
        run_id, status, candidates, goal = await self._repository.candidates_for_ranking(job=job, local_date=local_date)
        if status == "ranked":
            return DailyDiscoveryResult(local_date=local_date, selected_count=0, already_completed=True)
        groups: dict[UUID, list[DiscoveryCandidate]] = defaultdict(list)
        for candidate in candidates:
            groups[candidate.topic_slot_id].append(candidate)
        ranked_by_slot: list[tuple[int, UUID, list[DiscoveryCandidate]]] = []
        for slot_id, group in groups.items():
            order = await self._ranker.rank(job=job, research_goal=goal, candidates=tuple(group))
            allowed = {candidate.canonical_id for candidate in group}
            if set(order) != allowed or len(order) != len(group):
                raise DailyDiscoveryStateError("Gemini ranking must return each eligible candidate exactly once")
            by_id = {candidate.canonical_id: candidate for candidate in group}
            ranked_by_slot.append((group[0].topic_rank, slot_id, [by_id[item] for item in order]))
        ranked_by_slot.sort(key=lambda item: (item[0], str(item[1])))
        selected: list[DiscoveryCandidate] = [items[0] for _, _, items in ranked_by_slot if items]
        for _, _, items in ranked_by_slot:
            for candidate in items[1:]:
                if len(selected) >= MAX_DAILY_OFFERS:
                    break
                selected.append(candidate)
            if len(selected) >= MAX_DAILY_OFFERS:
                break
        return await self._repository.publish_ranked(
            run_id=run_id, job=job, local_date=local_date, selected=tuple(selected[:MAX_DAILY_OFFERS]),
        )

    async def _search(self, category_key: str, category_name: str, start: datetime, end: datetime) -> list[RawCandidate]:
        plan = build_search_plan(
            category_key=category_key, keyword_variant="broad", keywords=[category_name],
            limit=10, date_from=start, date_to=end,
        )
        return list((await execute_search(self._arxiv, plan)).candidates)


__all__ = [
    "AsyncpgDailyDiscoveryRepository", "DailyDiscoveryService", "DailyDiscoveryStateError",
    "DailyRankingPort", "DISCOVERY_ROUTE_VERSION", "MAX_FALLBACK_WINDOWS",
]
