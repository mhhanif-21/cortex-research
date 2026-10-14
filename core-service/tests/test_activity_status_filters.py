"""Memvalidasi filter Activity terhadap PostgreSQL dan gerbang HTTP nyata."""

import os
from datetime import datetime, timezone
from uuid import uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import httpx
import pytest

from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.app import create_app
from core_service.domain.paper_repository import set_paper_read_repo
from core_service.infrastructure.paper_runtime import AsyncpgPaperRepository


@pytest.mark.asyncio
async def test_activity_failed_filter_paginates_and_isolates_scope(monkeypatch):
    """Memastikan paper gagal terpisah dari selesai dan scope lain pada setiap halaman."""
    monkeypatch.setenv("CORE_RUNTIME_MODE", "test")
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    repository = AsyncpgPaperRepository(pool)
    tenant, user = str(uuid4()), str(uuid4())
    expected = set()
    try:
        for target_tenant, target_user, status in (
            (tenant, user, "report_failed"), (tenant, user, "report_failed"),
            (tenant, user, "report_ready"), (str(uuid4()), user, "report_failed"),
            (tenant, str(uuid4()), "report_failed"), (tenant, user, "deferred"),
        ):
            paper_id = str(uuid4())
            await repository.save_canonical_paper(
                paper_id=paper_id, tenant_id=target_tenant, user_id=target_user,
                arxiv_id=f"2601.{uuid4().int}", source_revision="v1", title="Activity integration",
                authors=["Researcher"], abstract_en="Scope and pagination verification",
                published_at=datetime.now(timezone.utc), status=status,
            )
            if (target_tenant, target_user, status) == (tenant, user, "report_failed"):
                expected.add(paper_id)
        set_paper_read_repo(repository)
        app = create_app()

        async def context():
            """Menyediakan identitas pemilik untuk pengujian route dengan database nyata."""
            return RequestContext(
                correlation_id=uuid4(), idempotency_key="activity-filter-test",
                principal=Principal(user_id=user, scopes=[TenantScope(
                    tenant_id=tenant, role=Role.OWNER, status=MembershipStatus.ACTIVE,
                )]),
            )

        app.dependency_overrides[get_request_context] = context
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://core.test",
        ) as client:
            first = await client.get("/v1/papers?status=report_failed&page_size=1")
            assert first.status_code == 200
            body = first.json()
            second = await client.get("/v1/papers", params={
                "status": "report_failed", "page_size": 1, "cursor": body["next_cursor"],
            })
            assert second.status_code == 200
            assert {body["items"][0]["id"], second.json()["items"][0]["id"]} == expected
            assert second.json()["next_cursor"] is None
            assert body["items"][0]["report_status"] == "report_failed"
            completed = await client.get("/v1/papers?status=report_ready")
            assert len(completed.json()["items"]) == 1
            deferred = await client.get("/v1/papers?status=deferred")
            assert len(deferred.json()["items"]) == 1
            assert (await client.get("/v1/papers?status=invalid")).status_code == 422
    finally:
        set_paper_read_repo(None)
        await pool.close()
