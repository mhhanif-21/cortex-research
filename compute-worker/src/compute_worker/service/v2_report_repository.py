"""Adaptor transaksi PostgreSQL untuk publikasi laporan v2 atomik."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4

from contracts.api.v1.report_pipeline import PIPELINE_VERSION_HTML_SINGLE_PAPER_V2
from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.v2_report_checkpoint import V2_GRAPH_VERSION
from compute_worker.service.v2_report_models import (
    V2ArtifactStateError,
    V2ReportPublication,
    _sha256,
)


class V2ArtifactWriterRepository(Protocol):
    async def persist_success(
        self, publication: V2ReportPublication, job: Job, worker_id: str, now: datetime
    ) -> JobOutcome:
        """Publish all v2 artifacts in one database transaction."""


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

                report_id = publication.durable_report_id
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
                for asset in publication.private_assets():
                    await conn.execute(
                        """
                        INSERT INTO report_private_assets
                            (id, report_id, tenant_id, user_id, visual_id, object_key,
                             source_hash, content_hash, content_type, content_length, created_at)
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                        ON CONFLICT (report_id, visual_id) DO NOTHING
                        """,
                        asset.asset_id, report_id, asset.tenant_id, asset.user_id, asset.visual_id,
                        asset.object_key, asset.source_hash, asset.content_hash, asset.content_type,
                        len(asset.payload), now,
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


def _sha256_json(value: object) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return _sha256(canonical)
