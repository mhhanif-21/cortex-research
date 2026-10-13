"""Resolver format laporan default pengguna untuk jalur pembuatan job report."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from contracts.report_formats import (
    PIPELINE_VERSION_SOURCE_READTHROUGH,
    is_supported_pipeline_version,
)


async def fetch_default_pipeline_version(
    conn: Any, tenant_id: UUID, user_id: UUID
) -> str:
    """Membaca format laporan default pengguna dengan fallback format sumber tunggal."""

    value = await conn.fetchval(
        """
        SELECT generation_config->>'default_pipeline_version'
        FROM user_settings
        WHERE tenant_id = $1 AND user_id = $2
        """,
        tenant_id,
        user_id,
    )
    if not isinstance(value, str) or not is_supported_pipeline_version(value):
        return PIPELINE_VERSION_SOURCE_READTHROUGH
    return value


async def resolve_pipeline_version(
    conn: Any, tenant_id: UUID, user_id: UUID, requested: str | None
) -> str:
    """Memilih format eksplisit yang valid atau jatuh ke format default pengguna."""

    if requested is not None and is_supported_pipeline_version(requested):
        return requested
    return await fetch_default_pipeline_version(conn, tenant_id, user_id)


__all__ = ["fetch_default_pipeline_version", "resolve_pipeline_version"]
