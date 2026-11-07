"""Port persistensi dan primitif bersama untuk generasi laporan berversi."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Protocol
from uuid import UUID

from contracts.api.v1.report_pipeline import (
    ReportArtifactRead,
    ReportFacets,
    ReportFormats,
    ReportGenerationSubmission,
    ReportPage,
    ReportPipelineStatus,
    ReportSort,
)
from contracts.retry_configuration import (
    DEFAULT_MAX_ATTEMPTS_PER_DAY,
    get_max_attempts_per_day as _get_shared_max_attempts_per_day,
)


V2_REPORT_JOB_TYPE = "report_generation_v2"


def get_max_attempts_per_day() -> int:
    """Mengambil batas retry harian melalui konfigurasi bersama."""

    return _get_shared_max_attempts_per_day()


class ReportPipelineNotFoundError(ValueError):
    """The scoped report, paper, or generation job does not exist."""


class ReportPipelineConflictError(ValueError):
    """The paper cannot accept another report generation job right now."""


class PrivateAssetGateway(Protocol):
    """Storage operations allowed only after a tenant-scoped manifest lookup."""

    async def signed_read_url(self, object_key: str) -> str:
        """Return one short-lived URL for an authorized private object."""

    async def delete_objects(self, object_keys: tuple[str, ...]) -> None:
        """Delete only reconciled private object keys."""


def report_business_key(pipeline_version: str, paper_id: UUID) -> str:
    """Version-bound idempotency key namespace used by the shared job queue."""

    return f"report:{pipeline_version}:{paper_id}"


class ReportPipelineRepository(ABC):
    """Abstract submission and read port for the v2 report pipeline."""

    @abstractmethod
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
        """Mengirim permintaan laporan baru ke pipeline."""
        pass

    @abstractmethod
    async def get_status(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportPipelineStatus:
        """Mengambil status pipeline laporan."""
        pass

    @abstractmethod
    async def get_report(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportArtifactRead:
        """Mengambil artefak laporan beserta statusnya."""
        pass

    @abstractmethod
    async def list_paper_formats(
        self, *, tenant_id: str, user_id: str, paper_id: UUID
    ) -> ReportFormats:
        """List committed report formats for one paper in the caller scope."""
        pass

    @abstractmethod
    async def list_reports(
        self, *, tenant_id: str, user_id: str, cursor: str | None, page_size: int,
        keyword: str | None = None, contribution_type: str | None = None,
        min_rating: int | None = None, category: str | None = None,
        relevance_tag: str | None = None, status: str | None = None,
        generated_from: datetime | None = None, generated_to: datetime | None = None,
        pipeline_version: str | None = None,
        sort: ReportSort = "newest",
        group_by_paper: bool = False,
        format_id: UUID | None = None,
    ) -> ReportPage:
        """Mendaftar laporan pengguna dengan filter dan paginasi."""
        pass

    async def list_facets(self, *, tenant_id: str, user_id: str) -> ReportFacets:
        """Menyusun pilihan pustaka dari seluruh halaman laporan terotorisasi."""
        from contracts.report_formats import SUPPORTED_PIPELINE_VERSIONS, format_label
        from contracts.api.v1.report_pipeline import ReportFacetFormat

        from contracts.arxiv_catalog import ARXIV_TAXONOMY
        versions: set[str] = set()
        cursor = None
        while True:
            page = await self.list_reports(
                tenant_id=tenant_id, user_id=user_id, cursor=cursor, page_size=100
            )
            for item in page.items:
                if item.pipeline_version in SUPPORTED_PIPELINE_VERSIONS:
                    versions.add(str(item.pipeline_version))
            if page.next_cursor is None:
                break
            cursor = page.next_cursor
        return ReportFacets(
            categories=[group.name for group in ARXIV_TAXONOMY],
            formats=[
                ReportFacetFormat(pipeline_version=version, format_label=format_label(version))
                for version in sorted(versions)
            ],
        )

    @abstractmethod
    async def delete_report(self, *, tenant_id: str, user_id: str, report_id: UUID) -> None:
        """Delete one scoped report and its database dependents."""

    @abstractmethod
    async def rate_report(self, *, tenant_id: str, user_id: str, report_id: UUID, score: int) -> int:
        """Persist an idempotent score in the inclusive 1..10 range."""

    @abstractmethod
    async def get_asset_redirect(
        self, *, tenant_id: str, user_id: str, report_id: UUID, asset_id: UUID
    ) -> str:
        """Resolve one authorized private asset to a bounded signed URL."""

    @abstractmethod
    async def retry_job(
        self, *, tenant_id: str, user_id: str, job_id: UUID, correlation_id: UUID | None = None
    ) -> ReportPipelineStatus:
        """Trigger immediate retry for an eligible retryable job."""
