"""Persistence port for versioned report generation and safe report reads.

This module is the public facade: it aggregates the base port, cursor codec,
in-memory adapter, and asyncpg adapter under one import path.
"""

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
from core_service.domain.report_pipeline_in_memory import InMemoryReportPipelineRepository


_report_pipeline_repo: ReportPipelineRepository = InMemoryReportPipelineRepository()


def get_report_pipeline_repo() -> ReportPipelineRepository:
    """Return the process-bound report pipeline repository."""

    return _report_pipeline_repo


def set_report_pipeline_repo(repo: Optional[ReportPipelineRepository]) -> None:
    """Bind the production adapter, or reset to the deterministic in-memory default."""

    global _report_pipeline_repo
    _report_pipeline_repo = repo if repo is not None else InMemoryReportPipelineRepository()


async def configure_report_pipeline_repo_from_environment() -> object | None:
    """Bind the Core API to Supabase only when a runtime DATABASE_URL is present."""

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        return None
    import asyncpg

    pool = await asyncpg.create_pool(database_url, min_size=1, max_size=3)
    set_report_pipeline_repo(AsyncpgReportPipelineRepository(pool))
    return pool


__all__ = [
    "AsyncpgReportPipelineRepository",
    "InvalidReportCursorError",
    "InMemoryReportPipelineRepository",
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
