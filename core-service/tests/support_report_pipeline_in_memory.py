"""Adapter pipeline laporan in-memory deterministik khusus paket pengujian."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from contracts.api.v1.report_pipeline import (
    ReportArtifactRead,
    ReportFormatItem,
    ReportFormats,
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
from core_service.domain.report_pipeline_helpers import report_title, report_summary


class InMemoryReportPipelineRepository(ReportPipelineRepository):
    """Adapter pengujian deterministik; produksi selalu memakai adapter Asyncpg."""

    def __init__(self) -> None:
        self._submissions: dict[tuple[str, str, UUID, str, str], ReportGenerationSubmission] = {}
        self._statuses: dict[tuple[str, str, UUID], ReportPipelineStatus] = {}
        self._reports: dict[tuple[str, str, UUID], ReportArtifactRead] = {}
        self._metadata: dict[tuple[str, str, UUID], dict[str, object]] = {}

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
        rating = self._metadata.get((tenant_id, user_id, report_id), {}).get("rating")
        return ReportArtifactRead(
            report_id=result.report_id,
            paper_id=result.paper_id,
            pipeline_version=result.pipeline_version,
            format_label=result.format_label,
            markdown_content=result.markdown_content,
            html_content=result.html_content,
            rendered_html_hash=result.rendered_html_hash,
            signal=result.signal,
            rating=rating if isinstance(rating, int) else result.rating,
            generated_at=result.generated_at,
        )

    async def list_paper_formats(
        self, *, tenant_id: str, user_id: str, paper_id: UUID
    ) -> ReportFormats:
        """Menyajikan format tersimpan dari publikasi scope pengujian."""
        reports = [
            report for (tenant, user, _), report in self._reports.items()
            if tenant == tenant_id and user == user_id and report.paper_id == paper_id
        ]
        if not reports:
            raise ReportPipelineNotFoundError("paper not found")
        items = [
            ReportFormatItem(
                report_id=report.report_id,
                pipeline_version=report.pipeline_version,
                format_label=report.format_label or report.pipeline_version,
                generated_at=report.generated_at,
            )
            for report in reports
            if self._metadata.get((tenant_id, user_id, report.report_id), {}).get("status")
            == "report_ready"
            and not self._metadata.get((tenant_id, user_id, report.report_id), {}).get("deleted")
        ]
        return ReportFormats(items=items)

    async def list_reports(
        self, *, tenant_id: str, user_id: str, cursor: str | None, page_size: int,
        keyword: str | None = None, contribution_type: str | None = None, min_rating: int | None = None,
        category: str | None = None, relevance_tag: str | None = None, status: str | None = None,
        generated_from: datetime | None = None, generated_to: datetime | None = None,
        pipeline_version: str | None = None,
        sort: str = "newest",
        group_by_paper: bool = False,
    ) -> ReportPage:
        cursor_value = decode_report_cursor(cursor, sort=sort)
        report_status = status or "report_ready"
        reports = [
            report
            for (report_tenant, report_user, _), report in self._reports.items()
            if report_tenant == tenant_id and report_user == user_id
        ]

        def metadata_of(report: ReportArtifactRead) -> dict[str, object]:
            return self._metadata.get((tenant_id, user_id, report.report_id), {})

        # Seluruh filter produksi direplikasi di sini agar test adapter in-memory bermakna.
        reports = [
            report
            for report in reports
            if str(metadata_of(report).get("status", "report_ready")) == report_status
        ]
        if pipeline_version:
            reports = [report for report in reports if report.pipeline_version == pipeline_version]
        if keyword:
            needle = keyword.strip().casefold()
            reports = [
                report
                for report in reports
                if needle in report.markdown_content.casefold()
                or needle in str(metadata_of(report).get("title", "")).casefold()
            ]
        if contribution_type:
            reports = [
                report for report in reports
                if contribution_type in metadata_of(report).get("contribution_types", [])
            ]
        if category:
            reports = [
                report for report in reports
                if category in metadata_of(report).get("categories", [])
            ]
        if relevance_tag:
            reports = [
                report for report in reports
                if relevance_tag in metadata_of(report).get("relevance_tags", [])
            ]
        if min_rating is not None:
            reports = [
                report for report in reports
                if isinstance(metadata_of(report).get("rating"), int)
                and int(metadata_of(report)["rating"]) >= min_rating
            ]
        if generated_from is not None:
            reports = [report for report in reports if report.generated_at >= generated_from]
        if generated_to is not None:
            reports = [report for report in reports if report.generated_at <= generated_to]
        paper_ratings = {}
        for report in reports:
            paper_ratings[report.paper_id] = max(
                paper_ratings.get(report.paper_id, 0), int(metadata_of(report).get("rating") or 0)
            )
        def rating_of(report):
            """Menggunakan nilai maksimum paper hanya pada proyeksi kelompok."""
            return paper_ratings[report.paper_id] if group_by_paper else int(metadata_of(report).get("rating") or 0)

        def position(report):
            """Menyusun kunci urutan sesuai kontrak keyset produksi."""
            base = (report.generated_at, report.report_id)
            return (rating_of(report), *base) if sort == "highest_rated" else base

        if group_by_paper:
            newest = sorted(reports, key=lambda report: (report.generated_at, report.report_id), reverse=True)
            representatives = {}
            for report in newest:
                representatives.setdefault(report.paper_id, report)
            reports = list(representatives.values())
        reports.sort(key=position, reverse=sort != "oldest")
        if cursor_value is not None:
            boundary = (cursor_value[2], *cursor_value[:2]) if sort == "highest_rated" else cursor_value[:2]
            reports = [report for report in reports if
                       (position(report) > boundary if sort == "oldest" else position(report) < boundary)]

        has_more = len(reports) > page_size
        selected = reports[:page_size]
        items = [
            ReportListItem(
                id=report.report_id,
                paper_id=report.paper_id,
                status=str(metadata_of(report).get("status", "report_ready")),
                pipeline_version=report.pipeline_version,
                summary=report_summary(report.markdown_content),
                title=str(metadata_of(report).get("title") or report_title(report.markdown_content)),
                authors=list(metadata_of(report).get("authors", [])),
                categories=list(metadata_of(report).get("categories", [])),
                relevance_tags=list(metadata_of(report).get("relevance_tags", [])),
                contribution_types=list(metadata_of(report).get("contribution_types", [])),
                rating=(
                    int(metadata_of(report)["rating"])
                    if isinstance(metadata_of(report).get("rating"), int)
                    else None
                ),
                generated_at=report.generated_at,
                version=1,
            )
            for report in selected
        ]
        next_cursor = None
        if has_more and selected:
            last = selected[-1]
            next_cursor = encode_report_cursor(last.generated_at, last.report_id, sort=sort, rating=rating_of(last))
        return ReportPage(items=items, next_cursor=next_cursor)

    def publish_for_test(
        self, *, tenant_id: str, user_id: str, report: ReportArtifactRead, job_id: UUID,
        title: str | None = None, authors: list[str] | None = None,
        categories: list[str] | None = None, relevance_tags: list[str] | None = None,
        contribution_types: list[str] | None = None, rating: int | None = None,
        status: str = "report_ready",
    ) -> None:
        """Test-only bridge that simulates the worker's committed publication event."""

        self._reports[(tenant_id, user_id, report.report_id)] = report
        self._metadata[(tenant_id, user_id, report.report_id)] = {
            "title": title or report_title(report.markdown_content),
            "authors": list(authors or []),
            "categories": list(categories or []),
            "relevance_tags": list(relevance_tags or []),
            "contribution_types": list(contribution_types or []),
            "rating": rating,
            "status": status,
        }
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
        self._metadata.pop((tenant_id, user_id, report_id), None)

    async def rate_report(self, *, tenant_id: str, user_id: str, report_id: UUID, score: int) -> int:
        if not 1 <= score <= 10:
            raise ValueError("rating must be between 1 and 10")
        if (tenant_id, user_id, report_id) not in self._reports:
            raise ReportPipelineNotFoundError("report not found")
        self._metadata[(tenant_id, user_id, report_id)]["rating"] = score
        return score

    async def get_asset_redirect(
        self, *, tenant_id: str, user_id: str, report_id: UUID, asset_id: UUID
    ) -> str:
        raise ReportPipelineNotFoundError("report asset not found")
