"""Verifikasi reuse HTTP, kredensial per request, dan cleanup lifespan Core."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

import core_service.app as app_module
from core_service.infrastructure.private_asset_storage import SupabasePrivateAssetGateway
from core_service.infrastructure.runtime_bindings import capture_runtime_bindings
from core_service.infrastructure import supabase_runtime


@pytest.mark.asyncio
async def test_private_asset_requests_reuse_client_without_mixing_credentials():
    """Dua gateway memakai satu transport tanpa memutasi header default atau mencampur kunci."""
    requests = []

    async def storage(request):
        """Menggantikan hanya batas HTTP Supabase dan merekam header setiap operasi."""
        requests.append(request)
        await asyncio.sleep(0)
        return httpx.Response(200, json={"signedURL": "/object/sign/private-report-assets/object?token=signed"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(storage)) as client:
        first = SupabasePrivateAssetGateway(base_url="https://first.invalid", service_key="first-test-key", bucket="private-report-assets", client=client)
        second = SupabasePrivateAssetGateway(base_url="https://second.invalid", service_key="second-test-key", bucket="private-report-assets", client=client)
        urls = await asyncio.gather(first.signed_read_url("owner-a/asset"), second.signed_read_url("owner-b/asset"))
        await first.delete_objects(("owner-a/asset",))
        await first.delete_objects(())
        assert len(requests) == 3
        assert urls[0].startswith("https://first.invalid/storage/v1/object/sign/")
        assert urls[1].startswith("https://second.invalid/storage/v1/object/sign/")
        for request in requests:
            expected = "first-test-key" if request.url.host == "first.invalid" else "second-test-key"
            assert request.headers["authorization"] == f"Bearer {expected}"
            assert request.headers["apikey"] == expected
        assert "authorization" not in client.headers
        await first.aclose()
        assert not client.is_closed
    assert client.is_closed


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["success", "cancel", "startup"])
async def test_lifespan_closes_app_http_client_on_exit_or_startup_failure(monkeypatch, failure):
    """Client HTTP milik app ditutup pada sukses, cancellation, dan startup yang gagal."""
    app = SimpleNamespace(state=SimpleNamespace(core_runtime_mode="production", enabled_core_capabilities=frozenset({"library"}), core_runtime_bindings={}))
    clients = []
    original = httpx.AsyncClient
    pool = SimpleNamespace(close=AsyncMock())

    def client_factory(**kwargs):
        """Mencatat instance client tanpa membuka koneksi jaringan."""
        client = original(transport=httpx.MockTransport(lambda request: httpx.Response(200)))
        clients.append(client)
        return client

    async def configure(mode, capabilities, *, http_client):
        """Memeriksa injeksi client yang aktif pada batas komposisi startup."""
        assert http_client is clients[-1] and not http_client.is_closed
        if failure == "startup":
            raise ValueError("startup rejected")
        return pool

    monkeypatch.setattr(app_module.httpx, "AsyncClient", client_factory)
    monkeypatch.setattr(app_module, "configure_core_runtime_from_environment", configure)
    monkeypatch.setattr("core_service.infrastructure.daily_schedule_coordinator.reconcile_all_active_schedules", AsyncMock())
    error = None
    try:
        async with app_module._lifespan(app):
            assert not clients[0].is_closed
            if failure == "cancel":
                raise asyncio.CancelledError()
    except (ValueError, asyncio.CancelledError) as exc:
        error = exc
    assert (error is None) == (failure == "success")
    assert len(clients) == 1 and clients[0].is_closed
    assert app.state.core_runtime_bindings == {}
    assert pool.close.await_count == (0 if failure == "startup" else 1)


@pytest.mark.asyncio
async def test_runtime_configuration_failure_closes_created_database_pool(monkeypatch):
    """Binding gagal setelah pool dibuat tidak meninggalkan koneksi atau client milik runtime."""
    pool = SimpleNamespace(close=AsyncMock())
    monkeypatch.setenv("DATABASE_URL", "postgresql://runtime-test")
    monkeypatch.setenv("SUPABASE_URL", "https://runtime.invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "runtime-test-service-key")
    monkeypatch.setattr(supabase_runtime, "validate_core_runtime_configuration", lambda *args: None)
    monkeypatch.setattr(supabase_runtime, "auth_deps_configured", lambda: False)
    monkeypatch.setattr(supabase_runtime.asyncpg, "create_pool", AsyncMock(return_value=pool))

    def reject_binding(repo):
        """Menggagalkan komposisi setelah gateway terbentuk tanpa mengubah konfigurasi rahasia."""
        raise ValueError("binding rejected")

    monkeypatch.setattr(supabase_runtime, "set_notification_repo", reject_binding)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200))) as client:
        with capture_runtime_bindings(), pytest.raises(ValueError, match="binding rejected"):
            await supabase_runtime.configure_core_runtime_from_environment("production", frozenset({"library"}), http_client=client)
        assert not client.is_closed
    pool.close.assert_awaited_once()
