"""Orkestrasi service harian yang memisahkan pengambilan Arxiv dan publikasi ranking."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from compute_worker.domain.arxiv import ArxivPort, RawCandidate
from compute_worker.domain.arxiv_policy import ALLOWED_CATEGORIES, build_search_plan, execute_search
from compute_worker.domain.daily_discovery import DailyDiscoveryResult, DiscoveryCandidate
from compute_worker.domain.job import Job
from compute_worker.service.daily_discovery_common import (
    JAKARTA,
    MAX_DAILY_OFFERS,
    MAX_FALLBACK_WINDOWS,
    DailyDiscoveryStateError,
    DailyRankingPort,
    _CATEGORY_KEYS,
)
from compute_worker.service.daily_discovery_repository import AsyncpgDailyDiscoveryRepository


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
