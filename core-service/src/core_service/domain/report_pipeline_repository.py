"""Port persistensi untuk generasi laporan berversi dan pembacaan laporan yang aman."""

from __future__ import annotations

import os
from typing import Optional

from core_service.domain.report_cursor import (
    InvalidReportCursorError,
    decode_report_cursor,
    encode_report_cursor,
)
from core_service.domain.report_pipeline_asyncpg import AsyncpgReportPipelineRepository
from core_service.domain.report_pipeline_base import (
    PrivateAssetGateway,
    ReportPipelineConflictError,
    ReportPipelineNotFoundError,
    ReportPipelineRepository,
    V2_REPORT_JOB_TYPE,
    get_max_attempts_per_day,
    report_business_key,
)
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding
from core_service.infrastructure.database_settings import CORE_DATABASE_SERVER_SETTINGS


_report_pipeline_repo: Optional[ReportPipelineRepository] = None


def get_report_pipeline_repo() -> ReportPipelineRepository:
    """Return the process-bound repository and fail closed when unbound."""

    repository = get_runtime_binding("report_pipeline_repo", _report_pipeline_repo)
    if repository is None:
        raise RuntimeError("ReportPipelineRepository not configured")
    return repository


def set_report_pipeline_repo(repo: Optional[ReportPipelineRepository]) -> None:
    """Bind the production adapter or clear the binding fail-closed."""

    global _report_pipeline_repo
    if set_runtime_binding("report_pipeline_repo", repo):
        return
    _report_pipeline_repo = repo


async def configure_report_pipeline_repo_from_environment() -> object | None:
    """Bind the Core API to Supabase only when a runtime DATABASE_URL is present."""

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        return None
    import asyncpg

    pool = await asyncpg.create_pool(
        database_url,
        min_size=1,
        max_size=3,
        server_settings=CORE_DATABASE_SERVER_SETTINGS,
    )
    set_report_pipeline_repo(AsyncpgReportPipelineRepository(pool))
    return pool


__all__ = [
    "AsyncpgReportPipelineRepository",
    "InvalidReportCursorError",
    "PrivateAssetGateway",
    "ReportPipelineConflictError",
    "ReportPipelineNotFoundError",
    "ReportPipelineRepository",
    "V2_REPORT_JOB_TYPE",
    "configure_report_pipeline_repo_from_environment",
    "decode_report_cursor",
    "encode_report_cursor",
    "get_max_attempts_per_day",
    "get_report_pipeline_repo",
    "report_business_key",
    "set_report_pipeline_repo",
]
