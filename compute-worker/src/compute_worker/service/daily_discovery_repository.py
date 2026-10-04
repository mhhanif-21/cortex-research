"""Repositori durable asyncpg untuk workflow dua job daily discovery."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from compute_worker.domain.daily_discovery import (
    DiscoveryCandidate,
    DiscoveryTopicSlot,
)
from compute_worker.domain.job import Job
from compute_worker.service.daily_discovery_common import (
    DEFAULT_RESEARCH_GOAL,
    DailyDiscoveryStateError,
    _parse_authors,
)
from compute_worker.service.daily_discovery_publication import (
    DailyDiscoveryPublicationMixin,
)


class AsyncpgDailyDiscoveryRepository(DailyDiscoveryPublicationMixin):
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
