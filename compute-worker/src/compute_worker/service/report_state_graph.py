"""Bounded Gemini-backed report state graph for."""

from __future__ import annotations

from typing import Any

from compute_worker.service.report_source_resolver import (
    PrivateReportSourceResolver,
    ReportSourceResolutionError,
)
from compute_worker.service.report_state_graph_checkpoint import (
    _ReportStateGraphCheckpointMixin,
)
from compute_worker.service.report_state_graph_execute import (
    _ReportStateGraphExecuteMixin,
)
from compute_worker.service.report_state_graph_parsing import (
    _ReportStateGraphParsingMixin,
    _apply_content_quality_gate,
)
from compute_worker.service.report_state_graph_types import (
    HARD_CALL_CAP,
    MAX_FILTER_CALLS,
    MAX_REPAIR_CYCLES,
    MAX_RETRIES_PER_CALL,
    MAX_TRADEOFF_CALLS,
    CheckpointRecorder,
    ReportGraphResult,
    StateEvent,
    ValidationRecorder,
    _DELIMITER_RE,
    _GraphState,
)


class ReportStateGraph(
    _ReportStateGraphExecuteMixin,
    _ReportStateGraphCheckpointMixin,
    _ReportStateGraphParsingMixin,
):
    """Execute all report states through one bounded, lineage-aware port."""


class RealReportJobHandler:
    """Job-router adapter that resolves private source input before the graph."""

    def __init__(self, graph: ReportStateGraph, source_resolver: PrivateReportSourceResolver) -> None:
        self._graph = graph
        self._source_resolver = source_resolver

    async def handle(self, job: Any, context: Any) -> Any:
        from compute_worker.domain.job import JobOutcome

        source_ref = job.business_key if str(job.business_key or "").startswith("private://") else None
        if source_ref is None and str(job.payload_ref or "").startswith("private://"):
            source_ref = job.payload_ref
        if source_ref is None:
            return JobOutcome.FAILED
        try:
            source = self._source_resolver.resolve(source_ref)
        except ReportSourceResolutionError:
            return JobOutcome.FAILED
        result = await self._graph.execute(
            run_id=context.correlation_id,
            job_id=job.id,
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            attempt=max(1, job.attempt_count),
            source=source,
            deadline_at=context.deadline,
        )
        if result.status == "SUCCEEDED":
            return JobOutcome.SUCCEEDED
        if result.status == "FAILED_RETRYABLE":
            return JobOutcome.RETRYABLE
        return JobOutcome.FAILED


__all__ = [
    "HARD_CALL_CAP", "MAX_RETRIES_PER_CALL", "RealReportJobHandler", "ReportGraphResult",
    "ReportStateGraph", "StateEvent",
]
