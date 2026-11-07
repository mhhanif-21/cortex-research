"""Kontrak API publik berversi untuk pipeline laporan satu paper HTML."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator, model_validator

from ...report_formats import PIPELINE_VERSION_SOURCE_READTHROUGH
from ...validation import ContractBaseModel
from ...report_document import ReportDocument


PIPELINE_VERSION_HTML_SINGLE_PAPER_V2 = PIPELINE_VERSION_SOURCE_READTHROUGH
BuiltinPipelineVersion = Literal[
    "html_single_paper_v2",
    "prose_summary_v1",
    "aspect_matrix_v1",
    "number_facts_v1",
    "critical_review_v1",
]
PipelineVersion = BuiltinPipelineVersion | Literal["custom_format_v1"]
ReportJobStatus = Literal["queued", "running", "retryable", "succeeded", "failed"]
ReportSort = Literal["newest", "oldest", "highest_rated"]


class _PublicApiContract(ContractBaseModel):
    """HTTP JSON accepts UUID/timestamp strings but still rejects unknown fields."""

    model_config = ConfigDict(extra="forbid", strict=False, populate_by_name=True)


def _non_blank(value: str) -> str:
    """Menolak nilai teks kosong setelah normalisasi spasi."""
    value = value.strip()
    if not value:
        raise ValueError("value must not be blank")
    return value


def validate_format_choice(value):
    """Memvalidasi satu referensi builtin atau pasangan ID dan revisi custom."""
    if (value.format_id is None) != (value.format_revision is None):
        raise ValueError("Custom format ID and revision must be supplied together")
    if value.format_id is not None and value.pipeline_version is not None:
        raise ValueError("Choose a builtin pipeline or a custom format reference")
    return value


class ReportGenerateRequest(_PublicApiContract):
    """Submit one versioned report generation job for a paper."""

    paper_id: UUID
    pipeline_version: BuiltinPipelineVersion | None = None
    format_id: UUID | None = None
    format_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def valid_format_reference(self):
        """Mewajibkan referensi custom lengkap tanpa mencampurnya dengan pilihan engine bawaan."""
        if (self.format_id is None) != (self.format_revision is None):
            raise ValueError("Custom format ID and revision must be supplied together")
        if self.format_id is not None and self.pipeline_version is not None:
            raise ValueError("Choose a builtin pipeline or a custom format reference")
        return self


class ReportGenerationSubmission(_PublicApiContract):
    """Safe acknowledgement returned immediately after a report submission."""

    job_id: UUID
    paper_id: UUID
    pipeline_version: PipelineVersion
    status: ReportJobStatus
    format_id: UUID | None = None
    format_revision: int | None = Field(default=None, ge=1)
    idempotency_key: str = Field(min_length=16, max_length=128)

    _validate_idempotency_key = field_validator("idempotency_key")(_non_blank)


class ReportPipelineStatus(_PublicApiContract):
    """Pollable, provider-safe lifecycle state for one v2 generation job."""

    job_id: UUID
    paper_id: UUID
    pipeline_version: PipelineVersion
    status: ReportJobStatus
    format_id: UUID | None = None
    format_revision: int | None = Field(default=None, ge=1)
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
    format_label: str | None = None
    format_id: UUID | None = None
    format_revision: int | None = Field(default=None, ge=1)
    document: ReportDocument | None = None
    markdown_content: str = Field(min_length=1)
    html_content: str | None = None
    rendered_html_hash: str | None = Field(default=None, pattern=r"^sha256:[0-9a-f]{64}$")
    signal: dict[str, object] = Field(default_factory=dict)
    rating: int | None = Field(default=None, ge=1, le=10)
    generated_at: datetime


class RatingRequest(_PublicApiContract):
    """Body JSON kanonik untuk penilaian laporan pada rentang 1 sampai 10."""

    score: int = Field(ge=1, le=10)


class ReportListItem(_PublicApiContract):
    """Committed report summary returned by the persistent report library."""

    id: UUID
    paper_id: UUID
    status: str
    pipeline_version: str | None = None
    format_id: UUID | None = None
    format_revision: int | None = Field(default=None, ge=1)
    format_label: str | None = None
    summary: str = Field(max_length=240)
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


class ReportFacetFormat(_PublicApiContract):
    """Satu format yang benar-benar tersedia pada pustaka pemanggil."""

    pipeline_version: PipelineVersion
    format_label: str
    format_id: UUID | None = None


class ReportFacets(_PublicApiContract):
    """Pilihan kategori dan format dari seluruh pustaka laporan pemanggil."""

    categories: list[str]
    formats: list[ReportFacetFormat]


class ReportFormatItem(_PublicApiContract):
    """Format laporan tersimpan yang dapat dibuka oleh pemilik paper."""

    report_id: UUID
    pipeline_version: PipelineVersion
    format_label: str
    format_id: UUID | None = None
    format_revision: int | None = Field(default=None, ge=1)
    generated_at: datetime


class ReportFormats(_PublicApiContract):
    """Daftar format selesai untuk satu paper dalam scope pemanggil."""

    items: list[ReportFormatItem]


__all__ = [
    "PIPELINE_VERSION_HTML_SINGLE_PAPER_V2",
    "PipelineVersion",
    "BuiltinPipelineVersion",
    "RatingRequest",
    "ReportArtifactRead",
    "ReportGenerateRequest",
    "ReportGenerationSubmission",
    "ReportFormatItem",
    "ReportFormats",
    "ReportFacetFormat",
    "ReportFacets",
    "ReportListItem",
    "ReportPage",
    "ReportJobStatus",
    "ReportSort",
    "ReportPipelineStatus",
]
