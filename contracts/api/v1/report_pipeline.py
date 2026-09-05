"""Public, versioned API contracts for the HTML single-paper report pipeline."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator

from ...validation import ContractBaseModel


PIPELINE_VERSION_HTML_SINGLE_PAPER_V2 = "html_single_paper_v2"
PipelineVersion = Literal["html_single_paper_v2"]
ReportJobStatus = Literal["queued", "running", "retryable", "succeeded", "failed"]


class _PublicApiContract(ContractBaseModel):
    """HTTP JSON accepts UUID/timestamp strings but still rejects unknown fields."""

    model_config = ConfigDict(extra="forbid", strict=False, populate_by_name=True)


def _non_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("value must not be blank")
    return value


class ReportGenerateRequest(_PublicApiContract):
    """Submit one versioned report generation job for a paper."""

    paper_id: UUID
    pipeline_version: PipelineVersion = PIPELINE_VERSION_HTML_SINGLE_PAPER_V2


class ReportGenerationSubmission(_PublicApiContract):
    """Safe acknowledgement returned immediately after a report submission."""

    job_id: UUID
    paper_id: UUID
    pipeline_version: PipelineVersion
    status: ReportJobStatus
    idempotency_key: str = Field(min_length=16, max_length=128)

    _validate_idempotency_key = field_validator("idempotency_key")(_non_blank)


class ReportPipelineStatus(_PublicApiContract):
    """Pollable, provider-safe lifecycle state for one v2 generation job."""

    job_id: UUID
    paper_id: UUID
    pipeline_version: PipelineVersion
    status: ReportJobStatus
    report_id: UUID | None = None
    failure_code: str | None = None
    next_attempt_at: datetime | None = None
    attempts_today: int | None = None
    max_attempts_per_day: int | None = None
    can_retry_now: bool | None = None
    error_reason: str | None = None
    updated_at: datetime
    paper_title: str | None = None
    paper_authors: list[str] | None = None


class ReportArtifactRead(_PublicApiContract):
    """The public final report surface; internal plans/checkpoints stay private."""

    report_id: UUID
    paper_id: UUID
    pipeline_version: PipelineVersion
    markdown_content: str = Field(min_length=1)
    html_content: str = Field(min_length=1)
    rendered_html_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    signal: dict[str, object]
    generated_at: datetime


class ReportListItem(_PublicApiContract):
    """Committed report summary returned by the persistent report library."""

    id: UUID
    paper_id: UUID
    status: str
    content_markdown: str = Field(min_length=1)
    signal_refs: list[UUID] = Field(default_factory=list)
    title: str = Field(min_length=1)
    authors: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    relevance_tags: list[str] = Field(default_factory=list)
    contribution_types: list[str] = Field(default_factory=list)
    rating: int | None = Field(default=None, ge=1, le=10)
    generated_at: datetime
    version: int = Field(default=1, ge=1)


class ReportPage(_PublicApiContract):
    """Keyset-paginated report summaries scoped to the authenticated user."""

    items: list[ReportListItem]
    next_cursor: str | None = None


__all__ = [
    "PIPELINE_VERSION_HTML_SINGLE_PAPER_V2",
    "PipelineVersion",
    "ReportArtifactRead",
    "ReportGenerateRequest",
    "ReportGenerationSubmission",
    "ReportListItem",
    "ReportPage",
    "ReportJobStatus",
    "ReportPipelineStatus",
]
