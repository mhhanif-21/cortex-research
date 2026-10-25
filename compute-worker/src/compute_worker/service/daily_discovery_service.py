"""Orkestrasi service harian yang memisahkan pengambilan Arxiv dan publikasi ranking."""

from __future__ import annotations

import hashlib
import logging
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from contracts.arxiv import resolve_catalog_entry
from contracts.daily_scheduling import resolve_user_timezone
from compute_worker.domain.arxiv import ArxivPort, RawCandidate, SearchInput
from compute_worker.domain.daily_discovery import DailyDiscoveryResult, DiscoveryCandidate
from compute_worker.domain.job import Job
from compute_worker.service.daily_discovery_common import (
    MAX_DAILY_OFFERS,
    MAX_FALLBACK_WINDOWS,
    DailyDiscoveryStateError,
    DailyRankingPort,
)
from compute_worker.service.daily_discovery_repository import AsyncpgDailyDiscoveryRepository


class DailyDiscoveryService:
    """Memisahkan pengambilan arXiv dan publikasi ranking harian yang idempoten."""

    def __init__(self, *, repository: AsyncpgDailyDiscoveryRepository, arxiv: ArxivPort, ranker: DailyRankingPort) -> None:
        """Mengikat repositori, pencarian sumber, dan pemeringkat pada satu layanan."""
        self._repository = repository
        self._arxiv = arxiv
        self._ranker = ranker

    @staticmethod
    def local_date(now: datetime | None = None, user_timezone: str | None = None) -> date:
        """Menghitung tanggal zona akun dengan resolver yang sama seperti scheduler."""
        value = now or datetime.now(timezone.utc)
        if value.tzinfo is None:
            raise ValueError("daily discovery clock must be timezone-aware")
        return value.astimezone(resolve_user_timezone(user_timezone)).date()

    async def _calendar(self, job: Job, now: datetime | None) -> tuple[date, ZoneInfo]:
        """Mempertahankan tanggal target job meskipun fetch/ranking melewati tengah malam."""
        tz_name = await self._repository.timezone_for(job)
        zone = resolve_user_timezone(tz_name)
        current = self.local_date(now, tz_name)
        prefix = "daily_fetch:" if job.type == "daily_fetch" else "daily-discovery:"
        if job.business_key and job.business_key.startswith(prefix):
            try:
                current = date.fromisoformat(job.business_key.removeprefix(prefix))
            except ValueError as exc:
                raise DailyDiscoveryStateError("daily job target date is invalid") from exc
        return current, zone

    async def fetch(self, job: Job, *, now: datetime | None = None) -> DailyDiscoveryResult:
        """Mengambil kandidat seluruh slot dengan degradasi terisolasi per slot."""

        local_date, zone = await self._calendar(job, now)
        run_id, status = await self._repository.get_or_create_run(job, local_date)
        if status in {"fetched", "ranked"}:
            return DailyDiscoveryResult(local_date=local_date, selected_count=0, already_completed=True)
        slots, _ = await self._repository.discovery_context(job)
        utc_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        local_day_start = datetime.combine(local_date, time.min, tzinfo=zone).astimezone(timezone.utc)
        day_end = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
        utc_now = min(utc_now, day_end)
        for slot in slots:
            entry = (slot.category_key, slot.category_name, slot.arxiv_category) if (
                slot.category_key and slot.arxiv_category
            ) else resolve_catalog_entry(slot.category_name)
            if entry is None:
                # Satu kategori tak terpetakan hanya menggagalkan slotnya sendiri.
                logging.getLogger(__name__).warning(
                    "Skipping active slot %s: category '%s' has no system taxonomy mapping",
                    slot.id, slot.category_name,
                )
                continue
            category_key, _, arxiv_category = entry
            current = await self._search(category_key, slot.category_name, arxiv_category, local_day_start, utc_now)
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
                fallback = await self._search(category_key, slot.category_name, arxiv_category, start, end)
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
        """Memeringkat kandidat tersisa lalu mempublikasikan daftar harian idempoten."""

        local_date, _ = await self._calendar(job, now)
        run_id, status, candidates, goal = await self._repository.candidates_for_ranking(job=job, local_date=local_date)
        if status == "ranked":
            return DailyDiscoveryResult(local_date=local_date, selected_count=0, already_completed=True)
        eligible = await self._repository.filter_excluded(job=job, candidates=candidates)
        groups: dict[UUID, list[DiscoveryCandidate]] = defaultdict(list)
        for candidate in eligible:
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
        ordered = self._offer_order(ranked_by_slot)
        return await self._repository.publish_ranked(
            run_id=run_id, job=job, local_date=local_date, candidates=tuple(ordered),
        )

    @staticmethod
    def _offer_order(
        ranked_by_slot: list[tuple[int, UUID, list[DiscoveryCandidate]]],
    ) -> list[DiscoveryCandidate]:
        """Menyusun tawaran: satu kandidat teratas per slot lalu sisa per peringkat slot."""

        ordered = [items[0] for _, _, items in ranked_by_slot if items]
        for _, _, items in ranked_by_slot:
            ordered.extend(items[1:])
        return ordered

    async def _search(
        self, category_key: str, category_name: str, arxiv_category: str, start: datetime, end: datetime
    ) -> list[RawCandidate]:
        """Menjalankan pencarian kategori sistem melalui port Arxiv bertipe."""

        query = f"cat:{arxiv_category}"
        request = SearchInput(
            keyword_variant="broad",
            keywords=[category_name],
            page=1,
            limit=MAX_DAILY_OFFERS,
            query_hash=hashlib.sha256(query.encode("utf-8")).hexdigest(),
            query=query,
            category_key=category_key,
            arxiv_category=arxiv_category,
            date_from=start,
            date_to=end,
            sort_by="submittedDate",
            sort_order="descending",
        )
        return list((await self._arxiv.search_arxiv(request)).candidates)
