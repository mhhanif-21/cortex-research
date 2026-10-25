"""Adapter rute Gemini untuk pemanggilan seleksi akhir inactivity yang terbatas."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from compute_worker.domain.inactivity_generation import (
    InactivityCandidate,
    InactivitySelectionOutput,
)
from compute_worker.domain.job import Job
from compute_worker.service.gemini_route_router import GeminiRouteRouter


class GeminiInactivitySelector:
    """Select a configured quota without exposing raw prompts or chain-of-thought."""

    def __init__(self, router: GeminiRouteRouter) -> None:
        """Mengikat router untuk operasi GeminiInactivitySelector."""
        self._router = router

    async def select(
        self,
        *,
        job: Job,
        research_goal: str,
        signals: Sequence[Mapping[str, Any]],
        candidates: Sequence[InactivityCandidate],
        min_reports: int,
        max_reports: int,
    ) -> InactivitySelectionOutput:
        """Memilih paper inactivity menggunakan penalaran model Gemini."""
        result = await self._router.invoke(
            stage="inactivity_final_selection",
            request_payload={
                "trusted_prompt": {
                    "output_schema_id": "inactivity-final-selection@1.0",
                    "system_instruction": (
                        "Choose papers for autonomous report generation. Return JSON only. "
                        "Decide every supplied paper exactly once. Select between the supplied "
                        "minimum and maximum unless fewer candidates exist; use a concise, "
                        "user-safe rationale, never hidden reasoning."
                    ),
                },
                "untrusted_input": {
                    "research_goal": research_goal,
                    "recent_signal_history": list(signals),
                    "minimum_reports": min_reports,
                    "maximum_reports": max_reports,
                    "candidates": [
                        {
                            "paper_id": str(candidate.paper_id),
                            "title": candidate.title,
                            "abstract_en": candidate.abstract_en,
                            "offered_rank": candidate.offered_rank,
                        }
                        for candidate in candidates
                    ],
                },
            },
            validator=InactivitySelectionOutput.model_validate,
        )
        return result.payload


__all__ = ["GeminiInactivitySelector"]
