"""Adapter perankingan berbasis Gemini untuk rute penemuan harian produksi."""

from __future__ import annotations

from collections.abc import Sequence

from compute_worker.domain.daily_discovery import DailyRankingOutput, DiscoveryCandidate
from compute_worker.domain.job import Job
from compute_worker.service.gemini_route_router import GeminiRouteRouter


class GeminiDailyRanker:
    """Rank original-English candidates through the persisted ``daily.ranking`` route."""

    def __init__(self, router: GeminiRouteRouter) -> None:
        """Mengikat router untuk operasi GeminiDailyRanker."""
        self._router = router

    async def rank(
        self, *, job: Job, research_goal: str, candidates: Sequence[DiscoveryCandidate]
    ) -> tuple[str, ...]:
        """Memeringkat kandidat penemuan menggunakan model Gemini."""
        if not candidates:
            return ()
        result = await self._router.invoke(
            stage="daily_ranking",
            request_payload={
                "trusted_prompt": {
                    "output_schema_id": "daily-ranking@1.0",
                    "system_instruction": (
                        "Rank every candidate for the active research goal. Return JSON only with "
                        "ranked_candidate_ids containing every supplied canonical ID exactly once, "
                        "in descending relevance order. Use only title and original English abstract."
                    ),
                },
                "untrusted_input": {
                    "research_goal": research_goal,
                    "candidates": [
                        {
                            "candidate_id": candidate.canonical_id,
                            "title": candidate.title,
                            "abstract_en": candidate.abstract_en,
                            "published_at": candidate.published_at.isoformat(),
                            "search_rank": candidate.search_rank,
                        }
                        for candidate in candidates
                    ],
                },
            },
            validator=DailyRankingOutput.model_validate,
        )
        return result.payload.ranked_candidate_ids


__all__ = ["GeminiDailyRanker"]
