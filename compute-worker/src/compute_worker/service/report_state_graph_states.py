"""Mixin tahap kandidat (filter dan tradeoff) untuk report state graph."""

from __future__ import annotations

from collections.abc import Awaitable, Mapping
import json
from typing import Callable, Optional, Sequence

from pydantic import BaseModel

from contracts.report_workflow import (
    CandidateFilterOutput,
    TradeoffOutput,
)
from compute_worker.domain.llm_lineage import ValidationStatus
from compute_worker.service.report_source_resolver import ComparatorSource
from compute_worker.service.report_state_graph_types import (
    MAX_FILTER_CALLS,
    MAX_TRADEOFF_CALLS,
    StateEvent,
    _GraphState,
)


class _ReportStateGraphStatesMixin:
    """Menjalankan tahap filter kandidat dan tradeoff secara berurutan."""

    async def _run_candidate_stages(
        self,
        *,
        state: _GraphState,
        events: list[StateEvent],
        candidate_ids: Sequence[str],
        candidate_sources: Mapping[str, Optional[ComparatorSource]],
        call_state: Callable[..., Awaitable[tuple[Optional[BaseModel], Optional[tuple[str, str]]]]],
        current_call_count: Callable[[], int],
    ) -> tuple[bool, Optional[tuple[str, str]]]:
        """Menjalankan tahap kandidat laporan dan memperbarui state graph secara berurutan."""
        ids = tuple(candidate_ids)[:MAX_FILTER_CALLS]
        for candidate_id in ids:
            comparator = candidate_sources.get(candidate_id)
            result, failure = await call_state(
                "2b_filter", "candidate-filter-output", CandidateFilterOutput,
                json.dumps(
                    {"candidate_id": candidate_id, "keywords": state.keywords.model_dump()},
                    ensure_ascii=False,
                ),
                comparator=comparator,
            )
            if failure:
                return False, failure
            state.filters.append(result)  # type: ignore[arg-type]

        accepted = [item for item in state.filters if item.status == "accepted"][:MAX_TRADEOFF_CALLS]
        comparator_available = bool(accepted)

        if not accepted:
            prompt = self._registry.get("2c_tradeoff")
            self._append_event(
                events, prompt, "2c_tradeoff", "tradeoff-output", current_call_count(),
                next_action="skip:no_accepted_candidates", error_code="NO_ACCEPTED_CANDIDATE",
                validation_status=ValidationStatus.PARTIAL.value,
            )
        for candidate in accepted:
            comparator = candidate_sources.get(candidate.candidate_id)
            result, failure = await call_state(
                "2c_tradeoff", "tradeoff-output", TradeoffOutput,
                json.dumps(
                    {"candidate": candidate.model_dump(), "keywords": state.keywords.model_dump()},
                    ensure_ascii=False,
                ),
                comparator=comparator,
            )
            if failure:
                return False, failure
            state.tradeoffs.append(result)  # type: ignore[arg-type]

        return comparator_available, None
