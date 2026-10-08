"""Runtime orchestration that connects the isolated v2 graph to atomic publication."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Mapping, Protocol
from uuid import uuid4

from compute_worker.domain.job import Job, JobOutcome, JobExecutionResult
from compute_worker.domain.router import JobContext
from compute_worker.domain.v2_report_checkpoint import V2ReportCheckpoint
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.html_report_pipeline import HtmlSinglePaperReportGraph
from compute_worker.service.v2_report_persistence import (
    V2ArtifactWriter,
    V2ReportPublication,
)


class V2NormalizedPaperLoader(Protocol):
    """Loads a trusted normalized source and only controlled local asset URLs."""

    async def load(self, job: Job) -> tuple[NormalizedPaper, Mapping[str, str]]:
        """Return source input for this exact job; source acquisition remains outside this port."""


class V2ReportExecutionService:
    """Execute one source-bound v2 run and publish only a complete outcome."""

    def __init__(
        self,
        *,
        source_loader: V2NormalizedPaperLoader,
        graph: HtmlSinglePaperReportGraph,
        artifact_writer: V2ArtifactWriter,
    ) -> None:
        self._source_loader = source_loader
        self._graph = graph
        self._artifact_writer = artifact_writer

    async def handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        paper, controlled_asset_urls = await self._source_loader.load(job)
        remaining_seconds = (context.deadline - datetime.now(timezone.utc)).total_seconds()
        if remaining_seconds <= 0:
            return JobExecutionResult.retryable_failure(failure_code="DEADLINE_EXCEEDED")
        provider = getattr(self._graph, "_provider", None)
        try:
            if hasattr(provider, "prepare_job"):
                await provider.prepare_job(job)
            result = await asyncio.wait_for(
                self._graph.execute(
                    paper=paper, controlled_asset_urls=dict(controlled_asset_urls)
                ),
                timeout=remaining_seconds,
            )
        except TimeoutError:
            # The queue records this as one retryable attempt; the graph has
            # no opportunity to publish a partial result.
            return JobExecutionResult.retryable_failure(failure_code="PROVIDER_TIMEOUT")
        finally:
            if hasattr(provider, "release_job"):
                provider.release_job(job)
        if result.status != "SUCCEEDED":
            # LeaseManager owns the persisted same-day retry window. A source
            # rejection is terminal for this job shape; provider, budget, and
            # quality failures remain retryable under UC-004/A4.
            failure_code = getattr(result, "failure_code", None) or result.summary.terminal_outcome or "REPORT_QUALITY_FAILED"
            terminal_codes = {
                "SOURCE_REJECTED",
                "PROVIDER_AUTH",
                "PROVIDER_CREDENTIAL_UNAVAILABLE",
                "PROVIDER_APPROVAL_DENIED",
                "PROVIDER_REQUEST_INVALID",
                "PROVIDER_INPUT_TOO_LARGE",
                "MODEL_ROUTE_INVALID",
                "SCHEMA_INVALID",
                "VALIDATION_ERROR",
                "PIPELINE_VERSION_INCOMPATIBLE",
            }
            if result.summary.terminal_outcome == "source_rejected" or failure_code in terminal_codes:
                return JobExecutionResult.terminal_failure(failure_code=failure_code)
            return JobExecutionResult.retryable_failure(failure_code=failure_code)

        now = datetime.now(timezone.utc)
        checkpoint = V2ReportCheckpoint(
            run_id=uuid4(),
            job_id=job.id,
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            source_hash=paper.source_hash,
            completed_stages=("rendered",),
            next_stage="published",
            checkpoint_hash="",
            created_at=now,
            updated_at=now,
        )
        checkpoint = V2ReportCheckpoint(
            **{**checkpoint.__dict__, "checkpoint_hash": checkpoint.compute_hash()}
        )
        publication = V2ReportPublication(
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            paper_id=_paper_id_from_business_key(job.business_key),
            job_id=job.id,
            run_id=checkpoint.run_id,
            paper=paper,
            result=result,
            checkpoint=checkpoint,
        )
        return await self._artifact_writer.persist_result(publication, job, now=now)


def _paper_id_from_business_key(value: str | None):
    """Require a supported Core-created versioned key; never guess a paper identity."""

    from uuid import UUID

    from contracts.report_formats import pipeline_version_from_business_key

    if not value:
        raise ValueError("report job has no compatible pipeline-version business key")
    pipeline_version_from_business_key(value)
    try:
        return UUID(value.rsplit(":", 1)[-1])
    except ValueError as exc:
        raise ValueError("report job has an invalid paper identifier") from exc


__all__ = ["V2NormalizedPaperLoader", "V2ReportExecutionService"]
