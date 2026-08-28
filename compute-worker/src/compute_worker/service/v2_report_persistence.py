"""Atomic publication boundary for the ``html_single_paper_v2`` pipeline.

Only a fully rendered, quality-passing v2 result reaches this writer.  The
PostgreSQL adapter commits the legacy-readable report row and every private
versioned artifact in one transaction, or publishes nothing.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Protocol
from uuid import UUID, uuid4

from contracts.api.v1.report_pipeline import PIPELINE_VERSION_HTML_SINGLE_PAPER_V2
from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.v2_report_checkpoint import (
    V2_GRAPH_VERSION,
    V2ReportCheckpoint,
)
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.html_report_pipeline import HtmlReportPipelineResult


class V2ArtifactValidationError(ValueError):
    """The v2 graph result is incomplete, unsafe, or incompatible for publication."""


class V2ArtifactStateError(RuntimeError):
    """The durable job/paper state cannot safely accept a v2 publication."""


@dataclass(frozen=True)
class V2ReportPublication:
    """All inputs needed for one atomic v2 report publication."""

    tenant_id: UUID
    user_id: UUID
    paper_id: UUID
    job_id: UUID
    run_id: UUID
    paper: NormalizedPaper
    result: HtmlReportPipelineResult
    checkpoint: V2ReportCheckpoint

    def validate(self) -> None:
        result = self.result
        if self.paper.pipeline_version != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2:
            raise V2ArtifactValidationError("normalized paper uses an unsupported pipeline version")
        if self.job_id != self.checkpoint.job_id or self.run_id != self.checkpoint.run_id:
            raise V2ArtifactValidationError("checkpoint lineage does not match publication")
        if self.tenant_id != self.checkpoint.tenant_id or self.user_id != self.checkpoint.user_id:
            raise V2ArtifactValidationError("checkpoint scope does not match publication")
        if self.paper.source_hash != self.checkpoint.source_hash or not self.checkpoint.is_hash_valid():
            raise V2ArtifactValidationError("checkpoint does not bind the normalized source")
        if result.status != "SUCCEEDED" or result.summary.terminal_outcome != "succeeded":
            raise V2ArtifactValidationError("only a succeeded v2 pipeline result can be published")
        if result.summary.pipeline_version != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2:
            raise V2ArtifactValidationError("result uses an unsupported pipeline version")
        if any(
            artifact is None
            for artifact in (
                result.content_plan,
                result.structure_plan,
                result.section_bodies,
                result.quality,
                result.report,
                result.signal,
                result.rendered_html,
            )
        ):
            raise V2ArtifactValidationError("a succeeded v2 result must contain every final artifact")
        assert result.quality is not None
        assert result.report is not None
        assert result.rendered_html is not None
        if not result.quality.passed:
            raise V2ArtifactValidationError("quality gate did not pass")
        if result.quality.materialized_hash != _sha256(result.report.markdown_content):
            raise V2ArtifactValidationError("quality result is not bound to canonical markdown")
        if result.report.pipeline_version != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2:
            raise V2ArtifactValidationError("canonical markdown version does not match pipeline")
        if result.rendered_html.pipeline_version != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2:
            raise V2ArtifactValidationError("rendered HTML version does not match pipeline")
        if result.rendered_html.content_hash != _sha256(result.rendered_html.html_content):
            raise V2ArtifactValidationError("rendered HTML hash is invalid")

    @property
    def markdown_hash(self) -> str:
        assert self.result.report is not None
        return _sha256(self.result.report.markdown_content)

    def artifact_payload(self) -> dict[str, object]:
        """Return private persisted artifacts without raw provider outputs or prompts."""

        self.validate()
        result = self.result
        assert result.content_plan is not None
        assert result.structure_plan is not None
        assert result.section_bodies is not None
        assert result.quality is not None
        assert result.signal is not None
        assert result.rendered_html is not None
        return {
            "normalized_paper": asdict(self.paper),
            "content_plan": result.content_plan.model_dump(mode="json"),
            "structure_plan": result.structure_plan.model_dump(mode="json"),
            "section_bodies": result.section_bodies.model_dump(mode="json"),
            "quality_result": result.quality.model_dump(mode="json"),
            "provider_summary": result.summary.model_dump(mode="json"),
            "signal": result.signal.model_dump(mode="json"),
            "checkpoint": self.checkpoint.to_dict(),
            "provenance": {
                "pipeline_version": PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
                "graph_version": V2_GRAPH_VERSION,
                "source_hash": self.paper.source_hash,
                "run_id": str(self.run_id),
                "reportable_section_ids": list(self.result.report.source_section_ids),
                "visual_ids": list(self.result.report.visual_ids),
            },
        }


class V2ArtifactWriterRepository(Protocol):
    async def persist_success(
        self, publication: V2ReportPublication, job: Job, worker_id: str, now: datetime
    ) -> JobOutcome:
        """Publish all v2 artifacts in one database transaction."""


class V2ReportCompletionNotifier(Protocol):
    """Post-commit boundary for a v2 completion notification."""

    async def notify_report_complete(
        self, publication: V2ReportPublication, job: Job
    ) -> object:
        """Persist/deliver the event without owning the report transaction."""


class V2ArtifactWriter:
    """Validate and delegate one durable v2 publication."""

    def __init__(
        self,
        repository: V2ArtifactWriterRepository,
        worker_id: str,
        report_notifier: V2ReportCompletionNotifier | None = None,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id is required")
        self._repository = repository
        self._worker_id = worker_id
        self._report_notifier = report_notifier

    async def persist_result(
        self,
        publication: V2ReportPublication,
        job: Job,
        *,
        now: datetime | None = None,
    ) -> JobOutcome:
        if publication.job_id != job.id:
            raise V2ArtifactValidationError("publication job_id does not match job")
        if publication.tenant_id != job.tenant_id or publication.user_id != job.user_id:
            raise V2ArtifactValidationError("publication scope does not match job")
        publication.validate()
        outcome = await self._repository.persist_success(
            publication, job, self._worker_id, now or datetime.now(timezone.utc)
        )
        if outcome == JobOutcome.SUCCEEDED and self._report_notifier:
            try:
                await self._report_notifier.notify_report_complete(publication, job)
            except Exception:
                # The report transaction has already committed.  Notification
                # failure must not cause a duplicate report attempt.
                import logging

                logging.getLogger(__name__).warning(
                    "V2 report completion notification failed after commit",
                    extra={"job_id": str(job.id)},
                )
        return outcome


class AsyncpgV2ArtifactWriterRepository:
    """PostgreSQL adapter owning v2 report publication atomicity."""

    def __init__(self, pool) -> None:
        self._pool = pool

    async def persist_success(
        self, publication: V2ReportPublication, job: Job, worker_id: str, now: datetime
    ) -> JobOutcome:
        publication.validate()
        payload = publication.artifact_payload()
        assert publication.result.report is not None
        assert publication.result.rendered_html is not None
        assert publication.result.signal is not None
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                job_row = await conn.fetchrow(
                    "SELECT * FROM job_queue WHERE job_id = $1 FOR UPDATE", job.id
                )
                if job_row is None:
                    raise V2ArtifactStateError("job does not exist")
                if str(job_row["status"]) == "succeeded":
                    return await self._duplicate_success(conn, publication, job.id)
                self._assert_job_scope_and_lease(job_row, job, worker_id, now)

                paper_row = await conn.fetchrow(
                    "SELECT id, tenant_id, user_id, status FROM papers WHERE id = $1 FOR UPDATE",
                    publication.paper_id,
                )
                if paper_row is None:
                    raise V2ArtifactStateError("paper does not exist")
                if (
                    paper_row["tenant_id"] != publication.tenant_id
                    or paper_row["user_id"] != publication.user_id
                ):
                    raise V2ArtifactStateError("paper scope does not match publication")
                if str(paper_row["status"]) != "processing":
                    raise V2ArtifactStateError(
                        f"paper is not processing: {paper_row['status']}"
                    )

                report_id = uuid4()
                signal_id = uuid4()
                artifact_id = uuid4()
                await conn.execute(
                    """
                    INSERT INTO reports
                        (id, tenant_id, user_id, paper_id, job_id, pipeline_version,
                         content_markdown, content_hash, status, generated_at,
                         created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'report_ready',
                            $9, $9, $9, 1)
                    """,
                    report_id, publication.tenant_id, publication.user_id, publication.paper_id,
                    job.id, PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
                    publication.result.report.markdown_content, publication.markdown_hash, now,
                )
                await conn.execute(
                    """
                    INSERT INTO report_pipeline_artifacts
                        (id, report_id, tenant_id, user_id, job_id, run_id,
                         pipeline_version, graph_version, source_hash,
                         normalized_paper_json, content_plan_json, structure_plan_json,
                         section_bodies_json, quality_result_json, provider_summary_json,
                         signal_json, checkpoint_json, provenance_json,
                         rendered_html, rendered_html_hash, created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9,
                            $10::jsonb, $11::jsonb, $12::jsonb, $13::jsonb, $14::jsonb,
                            $15::jsonb, $16::jsonb, $17::jsonb, $18::jsonb,
                            $19, $20, $21, $21, 1)
                    """,
                    artifact_id, report_id, publication.tenant_id, publication.user_id,
                    job.id, publication.run_id, PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
                    V2_GRAPH_VERSION, publication.paper.source_hash,
                    *(
                        json.dumps(payload[key], ensure_ascii=False, sort_keys=True)
                        for key in (
                            "normalized_paper", "content_plan", "structure_plan", "section_bodies",
                            "quality_result", "provider_summary", "signal", "checkpoint", "provenance",
                        )
                    ),
                    publication.result.rendered_html.html_content,
                    publication.result.rendered_html.content_hash,
                    now,
                )
                signal_json = payload["signal"]
                await conn.execute(
                    """
                    INSERT INTO report_signals
                        (id, tenant_id, user_id, report_id, schema_version, signal_json,
                         signal_hash, created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, '2.0', $5::jsonb, $6, $7, $7, 1)
                    """,
                    signal_id, publication.tenant_id, publication.user_id, report_id,
                    json.dumps(signal_json, ensure_ascii=False, sort_keys=True),
                    _sha256_json(signal_json), now,
                )
                updated = await conn.execute(
                    """
                    UPDATE papers SET status = 'report_ready', updated_at = $2, version = version + 1
                    WHERE id = $1 AND tenant_id = $3 AND user_id = $4 AND status = 'processing'
                    """,
                    publication.paper_id, now, publication.tenant_id, publication.user_id,
                )
                self._assert_affected(updated, "paper status update")
                await conn.execute(
                    """
                    INSERT INTO exclusions
                        (id, tenant_id, user_id, paper_id, reason, created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, 'report_generated', $5, $5, 1)
                    ON CONFLICT (user_id, paper_id) DO NOTHING
                    """,
                    uuid4(), publication.tenant_id, publication.user_id, publication.paper_id, now,
                )
                updated = await conn.execute(
                    """
                    UPDATE job_queue
                    SET status = 'succeeded', error_reason = NULL, lease_owner = NULL,
                        lease_expires_at = NULL, updated_at = $2, version = version + 1
                    WHERE job_id = $1 AND tenant_id = $3 AND user_id = $4 AND status = 'running'
                      AND lease_owner = $5 AND lease_expires_at > $2
                    """,
                    job.id, now, publication.tenant_id, publication.user_id, worker_id,
                )
                self._assert_affected(updated, "job terminal update")
                await conn.execute(
                    """
                    UPDATE job_attempts
                    SET status = 'succeeded', finished_at = $3,
                        error_code = NULL, updated_at = $3, version = version + 1
                    WHERE job_id = $1 AND attempt_number = $2 AND finished_at IS NULL
                    """,
                    job.id,
                    job.attempt_count,
                    now,
                )
                event = {
                    "outcome": JobOutcome.SUCCEEDED.value,
                    "report_id": str(report_id),
                    "artifact_id": str(artifact_id),
                    "pipeline_version": PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
                    "rendered_html_hash": publication.result.rendered_html.content_hash,
                }
                await conn.execute(
                    """
                    INSERT INTO job_events
                        (id, job_id, event_type, payload, correlation_id, created_at, updated_at)
                    VALUES ($1, $2, 'job_succeeded', $3::jsonb, $4, $5, $5)
                    """,
                    uuid4(), job.id, json.dumps(event, ensure_ascii=False), job.correlation_id, now,
                )
        return JobOutcome.SUCCEEDED

    async def _duplicate_success(self, conn, publication: V2ReportPublication, job_id: UUID) -> JobOutcome:
        row = await conn.fetchrow(
            """
            SELECT r.content_hash, a.rendered_html_hash, a.pipeline_version
            FROM reports r JOIN report_pipeline_artifacts a ON a.report_id = r.id
            WHERE r.job_id = $1 AND r.deleted_at IS NULL
            """,
            job_id,
        )
        assert publication.result.rendered_html is not None
        if (
            row is None
            or row["pipeline_version"] != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2
            or row["content_hash"] != publication.markdown_hash
            or row["rendered_html_hash"] != publication.result.rendered_html.content_hash
        ):
            raise V2ArtifactStateError("succeeded job has no matching v2 report outcome")
        return JobOutcome.SUCCEEDED

    @staticmethod
    def _assert_job_scope_and_lease(row, job: Job, worker_id: str, now: datetime) -> None:
        if row["tenant_id"] != job.tenant_id or row["user_id"] != job.user_id:
            raise V2ArtifactStateError("job scope does not match caller job")
        if str(row["status"]) != "running":
            raise V2ArtifactStateError(f"job is not running: {row['status']}")
        if row["lease_owner"] != worker_id:
            raise V2ArtifactStateError("worker does not own job lease")
        if row["lease_expires_at"] is None or row["lease_expires_at"] <= now:
            raise V2ArtifactStateError("job lease is expired")

    @staticmethod
    def _assert_affected(status: str, operation: str) -> None:
        if int(status.split()[-1]) != 1:
            raise V2ArtifactStateError(f"{operation} did not affect exactly one row")


def _sha256(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _sha256_json(value: object) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return _sha256(canonical)


__all__ = [
    "AsyncpgV2ArtifactWriterRepository",
    "V2ArtifactStateError",
    "V2ArtifactValidationError",
    "V2ArtifactWriter",
    "V2ArtifactWriterRepository",
    "V2ReportCompletionNotifier",
    "V2ReportPublication",
]
