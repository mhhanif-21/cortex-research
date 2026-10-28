"""Memverifikasi kontrak HTTP redirect aset tanpa mengikuti Storage eksternal."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from core_service.api import reports


def test_asset_http_redirect_preserves_location_and_scope(monkeypatch):
    """Memastikan router meneruskan scope dan mengirim Location privat 307."""
    tenant_id, user_id, report_id, asset_id = (uuid4() for _ in range(4))
    target = "https://storage.invalid/storage/v1/object/sign/bucket/object?token=test"
    repository = SimpleNamespace(get_asset_redirect=AsyncMock(return_value=target))
    monkeypatch.setattr(reports, "get_report_pipeline_repo", lambda: repository)
    application = FastAPI()
    application.include_router(reports.router)
    application.dependency_overrides[reports.get_request_context] = lambda: SimpleNamespace(
        principal=SimpleNamespace(user_id=user_id)
    )
    application.dependency_overrides[reports.require_active_tenant] = lambda: SimpleNamespace(
        tenant_id=tenant_id
    )
    with TestClient(application) as client:
        response = client.get(
            f"/v1/reports/{report_id}/assets/{asset_id}", follow_redirects=False
        )
    assert response.status_code == 307
    assert response.headers["location"] == target
    repository.get_asset_redirect.assert_awaited_once_with(
        tenant_id=tenant_id, user_id=user_id, report_id=report_id, asset_id=asset_id
    )
