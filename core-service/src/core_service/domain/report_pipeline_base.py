"""Persistence port and shared primitives for versioned report generation."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Protocol
from uuid import UUID

from contracts.api.v1.report_pipeline import (
    ReportArtifactRead,
    ReportGenerationSubmission,
    ReportPage,
    ReportPipelineStatus,
)


V2_REPORT_JOB_TYPE = "report_generation_v2"
DEFAULT_MAX_ATTEMPTS_PER_DAY = 3


def get_max_attempts_per_day() -> int:
    """Resolve the positive daily retry cap, falling back to the safe default."""

    raw = os.getenv("REPORT_MAX_ATTEMPTS_PER_DAY")
    if raw is not None and raw.strip():
        try:
            val = int(raw.strip())
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_MAX_ATTEMPTS_PER_DAY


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

    @abstractmethod
    async def list_reports(
        self, *, tenant_id: str, user_id: str, cursor: str | None, page_size: int,
        keyword: str | None = None, contribution_type: str | None = None,
        min_rating: int | None = None, category: str | None = None,
        generated_from: datetime | None = None, generated_to: datetime | None = None,
    ) -> ReportPage:
        pass

    @abstractmethod
    async def delete_report(self, *, tenant_id: str, user_id: str, report_id: UUID) -> None:
        """Delete one scoped report and its database dependents."""
        pass

    @abstractmethod
    async def rate_report(self, *, tenant_id: str, user_id: str, report_id: UUID, score: int) -> int:
        """Persist an idempotent score in the inclusive 1..10 range."""
        pass

    @abstractmethod
    async def get_asset_redirect(
        self, *, tenant_id: str, user_id: str, report_id: UUID, asset_id: UUID
    ) -> str:
        """Resolve one authorized private asset to a bounded signed URL."""
        pass

    @abstractmethod
    async def retry_job(
        self, *, tenant_id: str, user_id: str, job_id: UUID, correlation_id: UUID | None = None
    ) -> ReportPipelineStatus:
        """Trigger immediate retry for an eligible retryable job."""
        pass
