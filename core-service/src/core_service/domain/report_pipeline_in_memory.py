"""Deterministic in-memory report pipeline adapter for local and test use."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from contracts.api.v1.report_pipeline import (
    ReportArtifactRead,
    ReportGenerationSubmission,
    ReportListItem,
    ReportPage,
    ReportPipelineStatus,
)
from contracts.report_formats import PIPELINE_VERSION_SOURCE_READTHROUGH
from core_service.domain.report_cursor import decode_report_cursor, encode_report_cursor
from core_service.domain.report_pipeline_base import (
    ReportPipelineNotFoundError,
    ReportPipelineRepository,
)
from core_service.domain.report_pipeline_helpers import report_title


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
        pipeline_version: str | None,
        idempotency_key: str,
        correlation_id: UUID,
    ) -> ReportGenerationSubmission:
        if pipeline_version is None:
            pipeline_version = PIPELINE_VERSION_SOURCE_READTHROUGH
        key = (tenant_id, user_id, paper_id, pipeline_version, idempotency_key)
        existing = self._submissions.get(key)
        if existing is not None:
            return existing
        # Satu paper hanya boleh memiliki satu job aktif; idempotency key yang
        # berbeda tetap memetakan ke submission aktif untuk paper yang sama.
        for (tenant, user, paper, version, _), candidate in self._submissions.items():
            if (
                tenant == tenant_id
                and user == user_id
                and paper == paper_id
                and version == pipeline_version
                and candidate.status in {"queued", "running", "retryable"}
            ):
                return candidate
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
            attempts_today=0,
            max_attempts_per_day=3,
            can_retry_now=False,
            updated_at=datetime.now(timezone.utc),
        )
        return created

    async def retry_job(
        self, *, tenant_id: str, user_id: str, job_id: UUID, correlation_id: UUID | None = None
    ) -> ReportPipelineStatus:
        status = self._statuses.get((tenant_id, user_id, job_id))
        if status is None:
            raise ReportPipelineNotFoundError("report generation job not found")
        updated = ReportPipelineStatus(
            job_id=status.job_id,
            paper_id=status.paper_id,
            pipeline_version=status.pipeline_version,
            status="queued",
            report_id=status.report_id,
            attempts_today=status.attempts_today,
            max_attempts_per_day=3,
            can_retry_now=False,
            updated_at=datetime.now(timezone.utc),
        )
        self._statuses[(tenant_id, user_id, job_id)] = updated
        return updated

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

    async def list_reports(
        self, *, tenant_id: str, user_id: str, cursor: str | None, page_size: int,
        keyword: str | None = None, contribution_type: str | None = None, min_rating: int | None = None,
        category: str | None = None, generated_from: datetime | None = None, generated_to: datetime | None = None,
    ) -> ReportPage:
        cursor_value = decode_report_cursor(cursor)
        reports = [
            report
            for (report_tenant, report_user, _), report in self._reports.items()
            if report_tenant == tenant_id and report_user == user_id
        ]
        if keyword:
            needle = keyword.casefold()
            reports = [report for report in reports if needle in report.markdown_content.casefold()]
        reports.sort(key=lambda item: (item.generated_at, item.report_id), reverse=True)
        if cursor_value is not None:
            reports = [
                report
                for report in reports
                if (report.generated_at, report.report_id) < cursor_value
            ]

        has_more = len(reports) > page_size
        selected = reports[:page_size]
        items = [
            ReportListItem(
                id=report.report_id,
                paper_id=report.paper_id,
                status="report_ready",
                pipeline_version=report.pipeline_version,
                content_markdown=report.markdown_content,
                title=report_title(report.markdown_content),
                generated_at=report.generated_at,
                version=1,
            )
            for report in selected
        ]
        next_cursor = None
        if has_more and selected:
            last = selected[-1]
            next_cursor = encode_report_cursor(last.generated_at, last.report_id)
        return ReportPage(items=items, next_cursor=next_cursor)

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

    async def delete_report(self, *, tenant_id: str, user_id: str, report_id: UUID) -> None:
        if self._reports.pop((tenant_id, user_id, report_id), None) is None:
            raise ReportPipelineNotFoundError("report not found")

    async def rate_report(self, *, tenant_id: str, user_id: str, report_id: UUID, score: int) -> int:
        if not 1 <= score <= 10:
            raise ValueError("rating must be between 1 and 10")
        if (tenant_id, user_id, report_id) not in self._reports:
            raise ReportPipelineNotFoundError("report not found")
        return score

    async def get_asset_redirect(
        self, *, tenant_id: str, user_id: str, report_id: UUID, asset_id: UUID
    ) -> str:
        raise ReportPipelineNotFoundError("report asset not found")
