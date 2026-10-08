"""Unit coverage for the report format default resolver."""

from __future__ import annotations

from uuid import uuid4

import pytest

from core_service.infrastructure.report_format_settings import (
    fetch_default_pipeline_version,
    resolve_pipeline_version,
)


class FakeConnection:
    """Minimal connection stub returning one generation_config value."""

    def __init__(self, value: object) -> None:
        self._value = value
        self.fetchval_calls = 0

    async def fetchval(self, *args: object) -> object:
        self.fetchval_calls += 1
        return self._value


@pytest.mark.asyncio
async def test_fetch_default_uses_supported_setting_or_source_fallback():
    tenant, user = uuid4(), uuid4()
    supported = FakeConnection("prose_summary_v1")
    assert await fetch_default_pipeline_version(supported, tenant, user) == "prose_summary_v1"

    for value in (None, "unknown_v9", 42):
        fallback = FakeConnection(value)
        assert (
            await fetch_default_pipeline_version(fallback, tenant, user)
            == "html_single_paper_v2"
        )


@pytest.mark.asyncio
async def test_resolve_prefers_valid_request_without_reading_settings():
    tenant, user = uuid4(), uuid4()
    conn = FakeConnection("critical_review_v1")
    assert (
        await resolve_pipeline_version(conn, tenant, user, "number_facts_v1")
        == "number_facts_v1"
    )
    assert conn.fetchval_calls == 0


@pytest.mark.asyncio
async def test_resolve_falls_back_to_default_when_request_missing_or_invalid():
    tenant, user = uuid4(), uuid4()
    for requested in (None, "unknown_v9"):
        conn = FakeConnection("aspect_matrix_v1")
        assert (
            await resolve_pipeline_version(conn, tenant, user, requested)
            == "aspect_matrix_v1"
        )
        assert conn.fetchval_calls == 1
