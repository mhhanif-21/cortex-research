"""Persistence port for versioned report generation and safe report reads."""

from __future__ import annotations

import os
import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from contracts.api.v1.report_pipeline import (
    PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
    ReportArtifactRead,
    ReportGenerationSubmission,
    ReportPipelineStatus,
)


V2_REPORT_JOB_TYPE = "report_generation_v2"


class ReportPipelineNotFoundError(ValueError):
    """The scoped report, paper, or generation job does not exist."""


def report_business_key(pipeline_version: str, paper_id: UUID) -> str:
    """Version-bound idempotency key namespace used by the shared job queue."""

    return f"report:{pipeline_version}:{paper_id}"


class ReportPipelineRepository(ABC):
    @abstractmethod
    async def submit(
        self,
        *,
        tenant_id: str,
        user_id: str,
        paper_id: UUID,
        pipeline_version: str,
        idempotency_key: str,
        correlation_id: UUID,
    ) -> ReportGenerationSubmission:
        pass

    @abstractmethod
    async def get_status(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportPipelineStatus:
        pass

    @abstractmethod
    async def get_report(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportArtifactRead:
        pass


class InMemoryReportPipelineRepository(ReportPipelineRepository):
    """Deterministic local/test adapter; production is bound to Asyncpg at startup."""

    def __init__(self) -> None:
        self._submissions: dict[tuple[str, str, UUID, str, str], ReportGenerationSubmission] = {}
        self._statuses: dict[tuple[str, str, UUID], ReportPipelineStatus] = {}
        self._reports: dict[tuple[str, str, UUID], ReportArtifactRead] = {}

    async def submit(
        self,
        *,
        tenant_id: str,
        user_id: str,
        paper_id: UUID,
        pipeline_version: str,
        idempotency_key: str,
        correlation_id: UUID,
    ) -> ReportGenerationSubmission:
        key = (tenant_id, user_id, paper_id, pipeline_version, idempotency_key)
        existing = self._submissions.get(key)
        if existing is not None:
            return existing
        created = ReportGenerationSubmission(
            job_id=uuid4(),
            paper_id=paper_id,
            pipeline_version=pipeline_version,
            status="queued",
            idempotency_key=idempotency_key,
        )
        self._submissions[key] = created
        self._statuses[(tenant_id, user_id, created.job_id)] = ReportPipelineStatus(
            job_id=created.job_id,
            paper_id=paper_id,
            pipeline_version=pipeline_version,
            status="queued",
            updated_at=datetime.now(timezone.utc),
        )
        return created

    async def get_status(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportPipelineStatus:
        result = self._statuses.get((tenant_id, user_id, report_id))
        if result is None:
            raise ReportPipelineNotFoundError("report generation job not found")
        return result

    async def get_report(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportArtifactRead:
        result = self._reports.get((tenant_id, user_id, report_id))
        if result is None:
            raise ReportPipelineNotFoundError("report not found")
        return result

    def publish_for_test(
        self, *, tenant_id: str, user_id: str, report: ReportArtifactRead, job_id: UUID
    ) -> None:
        """Test-only bridge that simulates the worker's committed publication event."""

        self._reports[(tenant_id, user_id, report.report_id)] = report
        self._statuses[(tenant_id, user_id, job_id)] = ReportPipelineStatus(
            job_id=job_id,
            paper_id=report.paper_id,
            pipeline_version=report.pipeline_version,
            status="succeeded",
            report_id=report.report_id,
            updated_at=report.generated_at,
        )


class AsyncpgReportPipelineRepository(ReportPipelineRepository):
    """Supabase/PostgreSQL adapter for Core's v2 submission/read surface."""

    def __init__(self, pool) -> None:
        self._pool = pool

    async def submit(
        self,
        *,
        tenant_id: str,
        user_id: str,
        paper_id: UUID,
        pipeline_version: str,
        idempotency_key: str,
        correlation_id: UUID,
    ) -> ReportGenerationSubmission:
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)
        business_key = report_business_key(pipeline_version, paper_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                paper = await conn.fetchrow(
                    "SELECT id FROM papers WHERE id = $1 AND tenant_id = $2 AND user_id = $3",
                    paper_id, tenant_uuid, user_uuid,
                )
                if paper is None:
                    raise ReportPipelineNotFoundError("paper not found")
                job_id = uuid4()
                row = await conn.fetchrow(
                    """
                    INSERT INTO job_queue
                        (job_id, tenant_id, user_id, job_type, business_key,
                         idempotency_key, contract_version, status, priority,
                         correlation_id, created_at, updated_at, version)
                    VALUES ($1, $2, $3, 'report_generation_v2', $4, $5, '2.0',
                            'queued', 0, $6, now(), now(), 1)
                    ON CONFLICT (user_id, job_type, business_key, idempotency_key)
                    DO UPDATE SET updated_at = job_queue.updated_at
                    RETURNING job_id, status
                    """,
                    job_id, tenant_uuid, user_uuid, business_key, idempotency_key, correlation_id,
                )
        return ReportGenerationSubmission(
            job_id=row["job_id"], paper_id=paper_id, pipeline_version=pipeline_version,
            status=_public_job_status(str(row["status"])), idempotency_key=idempotency_key,
        )

    async def get_status(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportPipelineStatus:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT j.job_id, j.business_key, j.status, j.error_reason, j.updated_at, r.id AS report_id,
                       r.paper_id, r.pipeline_version
                FROM job_queue j
                LEFT JOIN reports r ON r.job_id = j.job_id AND r.deleted_at IS NULL
                WHERE j.job_id = $1 AND j.tenant_id = $2 AND j.user_id = $3
                """,
                report_id, UUID(tenant_id), UUID(user_id),
            )
        if row is None or row["pipeline_version"] not in {None, PIPELINE_VERSION_HTML_SINGLE_PAPER_V2}:
            raise ReportPipelineNotFoundError("report generation job not found")
        paper_id = row["paper_id"]
        if paper_id is None:
            try:
                paper_id = UUID(str(row["business_key"]).rsplit(":", 1)[-1])
            except (AttributeError, ValueError) as exc:
                raise ReportPipelineNotFoundError("report generation job is invalid") from exc
        return ReportPipelineStatus(
            job_id=row["job_id"], paper_id=paper_id,
            pipeline_version=PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
            status=_public_job_status(str(row["status"])), report_id=row["report_id"],
            failure_code=_public_failure_code(row["error_reason"]), updated_at=row["updated_at"],
        )

    async def get_report(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportArtifactRead:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT r.id, r.paper_id, r.pipeline_version, r.content_markdown, r.generated_at,
                       a.rendered_html, a.rendered_html_hash, a.signal_json
                FROM reports r JOIN report_pipeline_artifacts a ON a.report_id = r.id
                WHERE r.id = $1 AND r.tenant_id = $2 AND r.user_id = $3
                  AND r.deleted_at IS NULL AND r.pipeline_version = $4
                """,
                report_id, UUID(tenant_id), UUID(user_id), PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
            )
        if row is None:
            raise ReportPipelineNotFoundError("report not found")
        signal = row["signal_json"]
        if isinstance(signal, str):
            signal = json.loads(signal)
        return ReportArtifactRead(
            report_id=row["id"], paper_id=row["paper_id"],
            pipeline_version=row["pipeline_version"], markdown_content=row["content_markdown"],
            html_content=row["rendered_html"], rendered_html_hash=row["rendered_html_hash"],
            signal=signal if isinstance(signal, dict) else {}, generated_at=row["generated_at"],
        )


def _public_job_status(status: str) -> str:
    if status == "running":
        return "running"
    if status == "succeeded":
        return "succeeded"
    if status in {"failed", "cancelled"}:
        return "failed"
    return "queued"


def _public_failure_code(value: object) -> str | None:
    allowed = {
        "FULL_TEXT_HTML_UNAVAILABLE", "SOURCE_NORMALIZATION_FAILED", "PROVIDER_UNAVAILABLE",
        "PROVIDER_BUDGET_EXHAUSTED", "REPORT_QUALITY_FAILED", "PIPELINE_VERSION_INCOMPATIBLE",
    }
    return str(value) if value in allowed else ("UNKNOWN_FAILURE" if value else None)


_report_pipeline_repo: ReportPipelineRepository = InMemoryReportPipelineRepository()


def get_report_pipeline_repo() -> ReportPipelineRepository:
    return _report_pipeline_repo


def set_report_pipeline_repo(repo: Optional[ReportPipelineRepository]) -> None:
    global _report_pipeline_repo
    _report_pipeline_repo = repo if repo is not None else InMemoryReportPipelineRepository()


async def configure_report_pipeline_repo_from_environment() -> object | None:
    """Bind the Core API to Supabase only when a runtime DATABASE_URL is present."""

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        return None
    import asyncpg

    pool = await asyncpg.create_pool(database_url)
    set_report_pipeline_repo(AsyncpgReportPipelineRepository(pool))
    return pool


__all__ = [
    "AsyncpgReportPipelineRepository",
    "InMemoryReportPipelineRepository",
    "ReportPipelineNotFoundError",
    "ReportPipelineRepository",
    "V2_REPORT_JOB_TYPE",
    "configure_report_pipeline_repo_from_environment",
    "get_report_pipeline_repo",
    "report_business_key",
    "set_report_pipeline_repo",
]
