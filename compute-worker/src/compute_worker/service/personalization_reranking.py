"""Adapter yang menerapkan satu skorer personalisasi pada dua rutenya yang disetujui."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from compute_worker.domain.daily_discovery import DiscoveryCandidate
from compute_worker.domain.inactivity_generation import (
    InactivityCandidate,
    InactivitySelectionDecision,
    InactivitySelectionExecution,
    InactivitySelectionOutput,
)
from compute_worker.domain.job import Job
from compute_worker.service.personalization_scoring import (
    PersonalizationCandidate,
    PersonalizationScoringPort,
)


class PersonalizedDailyRanker:
    """Use model-only daily ordering after its persisted BIZ-016 gate succeeds."""

    def __init__(self, *, scorer: PersonalizationScoringPort, fallback: Any) -> None:
        """Mengikat scorer, fallback untuk operasi PersonalizedDailyRanker."""
        self._scorer = scorer
        self._fallback = fallback

    async def rank(
        self, *, job: Job, research_goal: str, candidates: Sequence[DiscoveryCandidate]
    ) -> tuple[str, ...]:
        """Memeringkat kandidat harian dengan menggabungkan skor personalisasi."""
        outcome = await self._scorer.score(
            job=job,
            consumer="daily_ranking",
            candidates=tuple(
                PersonalizationCandidate(candidate_id=candidate.canonical_id, abstract_en=candidate.abstract_en)
                for candidate in candidates
            ),
        )
        if not outcome.scored:
            return await self._fallback.rank(job=job, research_goal=research_goal, candidates=candidates)
        by_id = {score.candidate_id: score for score in outcome.scores}
        if set(by_id) != {candidate.canonical_id for candidate in candidates}:
            return await self._fallback.rank(job=job, research_goal=research_goal, candidates=candidates)
        return tuple(
            candidate.canonical_id
            for candidate in sorted(
                candidates,
                key=lambda candidate: (
                    -by_id[candidate.canonical_id].predicted_interest_score,
                    candidate.search_rank,
                    -candidate.published_at.timestamp(),
                    candidate.canonical_id,
                ),
            )
        )


class PersonalizedInactivitySelector:
    """Model-pre-rank candidates, then always retain Gemini as the final selector."""

    def __init__(self, *, scorer: PersonalizationScoringPort, final_selector: Any) -> None:
        """Mengikat scorer, final_selector untuk operasi PersonalizedInactivitySelector."""
        self._scorer = scorer
        self._final_selector = final_selector

    async def select(
        self,
        *,
        job: Job,
        research_goal: str,
        signals: Sequence[Mapping[str, Any]],
        candidates: Sequence[InactivityCandidate],
        min_reports: int,
        max_reports: int,
    ) -> InactivitySelectionOutput | InactivitySelectionExecution:
        """Memilih paper inactivity dengan mempertimbangkan skor personalisasi."""
        outcome = await self._scorer.score(
            job=job,
            consumer="inactivity_pre_ranking",
            candidates=tuple(
                PersonalizationCandidate(
                    candidate_id=candidate.paper_revision_id,
                    abstract_en=candidate.abstract_en,
                )
                for candidate in candidates
            ),
        )
        if not outcome.scored:
            return await self._final_selector.select(
                job=job,
                research_goal=research_goal,
                signals=signals,
                candidates=candidates,
                min_reports=min_reports,
                max_reports=max_reports,
            )

        score_by_revision = {score.candidate_id: score for score in outcome.scores}
        if set(score_by_revision) != {candidate.paper_revision_id for candidate in candidates}:
            return await self._final_selector.select(
                job=job,
                research_goal=research_goal,
                signals=signals,
                candidates=candidates,
                min_reports=min_reports,
                max_reports=max_reports,
            )
        bounded_count = min(len(candidates), max_reports * 2)
        finalists = tuple(
            sorted(
                candidates,
                key=lambda candidate: (
                    -score_by_revision[candidate.paper_revision_id].predicted_interest_score,
                    candidate.offered_rank,
                    str(candidate.paper_id),
                ),
            )[:bounded_count]
        )
        final_output = await self._final_selector.select(
            job=job,
            research_goal=research_goal,
            signals=signals,
            candidates=finalists,
            min_reports=min_reports,
            max_reports=max_reports,
        )
        final_ids = {candidate.paper_id for candidate in finalists}
        if (
            {decision.paper_id for decision in final_output.decisions} != final_ids
            or len(final_output.decisions) != len(finalists)
        ):
            raise ValueError("Gemini final selector did not decide the bounded candidate subset")
        final_by_id = {decision.paper_id: decision for decision in final_output.decisions}
        merged = tuple(
            final_by_id[candidate.paper_id]
            if candidate.paper_id in final_by_id
            else InactivitySelectionDecision(
                paper_id=candidate.paper_id,
                selected=False,
                rationale="outside bounded personalization pre-ranking subset",
            )
            for candidate in candidates
        )
        return InactivitySelectionExecution(
            output=InactivitySelectionOutput(decisions=merged),
            final_selector_candidate_ids=frozenset(final_ids),
            personalization_model_version=outcome.model_version,
        )


__all__ = ["PersonalizedDailyRanker", "PersonalizedInactivitySelector"]
