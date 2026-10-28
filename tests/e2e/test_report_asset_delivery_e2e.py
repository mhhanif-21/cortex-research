"""Memverifikasi otorisasi manifest aset nyata melalui HTTP Core dan PostgreSQL."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from core_service.api import reports
from core_service.domain.report_pipeline_asyncpg import AsyncpgReportPipelineRepository
from tests.e2e import seed


@pytest.mark.asyncio
async def test_asset_redirect_requires_owned_active_report(harness, monkeypatch):
    """Menghasilkan report, memasang manifest nyata, lalu memeriksa scope dan penghapusan."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    await seed.seed_model_routes(harness.pool, tenant, user)
    papers = await seed.seed_papers(harness.pool, tenant, user, ("2601.00021",), status="accepted")
    submitted = await harness.core.post("/v1/reports/generate",
        json={"paper_id": str(papers[0]), "pipeline_version": "html_single_paper_v2"},
        headers=harness.auth_headers(user, idempotency_key="asset-report-generation"))
    assert submitted.status_code == 202
    await harness.drain()
    report_id = await harness.pool.fetchval("SELECT id FROM reports WHERE paper_id=$1", papers[0])
    assert report_id is not None
    asset_id = uuid4()
    key = f"tenants/{tenant}/users/{user}/reports/{report_id}/assets/{asset_id}.jpg"
    await harness.pool.execute(
        """INSERT INTO report_private_assets
        (id, report_id, tenant_id, user_id, visual_id, object_key, source_hash,
         content_hash, content_type, content_length)
        VALUES ($1,$2,$3,$4,'figure-1',$5,$6,$6,'image/jpeg',100)""",
        asset_id, report_id, tenant, user, key, "sha256:" + "a" * 64)
    target = f"https://storage.invalid/storage/v1/object/sign/private-report-assets/{key}?token=test"
    gateway = SimpleNamespace(signed_read_url=AsyncMock(return_value=target))
    repository = AsyncpgReportPipelineRepository(harness.pool, asset_gateway=gateway)
    monkeypatch.setattr(reports, "get_report_pipeline_repo", lambda: repository)
    path = f"/v1/reports/{report_id}/assets/{asset_id}"
    response = await harness.core.get(path, headers=harness.auth_headers(user), follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == target
    other_tenant, other_user = seed.new_scope()
    await seed.seed_scope(harness.pool, other_tenant, other_user)
    denied = await harness.core.get(path, headers=harness.auth_headers(other_user), follow_redirects=False)
    assert denied.status_code == 404
    await harness.pool.execute("UPDATE reports SET deleted_at=now() WHERE id=$1", report_id)
    deleted = await harness.core.get(path, headers=harness.auth_headers(user), follow_redirects=False)
    assert deleted.status_code == 404
    gateway.signed_read_url.assert_awaited_once_with(key)
