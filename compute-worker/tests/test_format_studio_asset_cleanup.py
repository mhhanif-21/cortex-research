"""Menguji kompensasi upload sumber Studio tanpa menghapus manifest yang sudah committed."""

from uuid import uuid4

import pytest

from compute_worker.service.format_studio.durable_sources import DurableStudioSources
from compute_worker.service.format_studio.storage import StudioStore
from tests.e2e.test_custom_format_visuals_e2e import VisualSources, AssetBoundary


@pytest.mark.asyncio
async def test_source_cleanup_preserves_committed_assets_and_compensates_uncommitted_attempt(tmp_path):
    """Attempt baru memakai kunci berbeda dan cleanup tidak menyentuh aset sumber committed."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    tenant, user = uuid4(), uuid4()
    assets = AssetBoundary()
    first = DurableStudioSources(VisualSources(store), room, tenant, user, assets, attempt_key="job:1")
    await first.attach("2401.00001v1")
    committed = {"sources": dict(room["sources"])}
    await first.reconcile_uploads(committed)
    assert assets.deleted == [] and len(assets.uploaded) == 1
    retry_room = dict(room, sources={})
    retry = DurableStudioSources(VisualSources(store), retry_room, tenant, user, assets, attempt_key="job:2")
    await retry.attach("2401.00001v1")
    assert assets.uploaded[0].object_key != assets.uploaded[1].object_key
    await retry.reconcile_uploads(committed)
    assert assets.deleted == [assets.uploaded[1].object_key]


class InterruptedUpload(AssetBoundary):
    """Menyimulasikan Storage terputus setelah sebagian byte diterima layanan eksternal."""

    async def put_assets(self, assets):
        """Mencatat upload sebelum menimbulkan kegagalan transport yang nyata bagi handler."""
        await super().put_assets(assets)
        raise OSError("Upload interrupted")


@pytest.mark.asyncio
async def test_partial_upload_failure_is_available_for_compensation(tmp_path):
    """Kegagalan upload tidak membutuhkan manifest room tersimpan untuk menghapus orphan attempt."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    assets = InterruptedUpload()
    sources = DurableStudioSources(VisualSources(store), room, uuid4(), uuid4(), assets, attempt_key="job:1")
    with pytest.raises(OSError, match="interrupted"):
        await sources.attach("2401.00001v1")
    await sources.reconcile_uploads({"sources": {}})
    assert assets.deleted == [assets.uploaded[0].object_key]


@pytest.mark.asyncio
async def test_supabase_asset_store_uploads_and_deletes_multiple_assets_concurrently():
    """Unggah dan hapus multi-aset gambar memakai koneksi klien bersama secara paralel."""
    import hashlib
    import httpx
    from compute_worker.integration.supabase_report_asset_store import SupabasePrivateReportAssetStore
    from compute_worker.service.v2_report_persistence import PrivateReportAsset

    seen_methods: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Merekam metode dan path Storage untuk memastikan seluruh aset diproses."""
        seen_methods.append((request.method, request.url.path))
        return httpx.Response(200)

    store = SupabasePrivateReportAssetStore(
        base_url="https://storage.example.org",
        service_key="fixture-storage-token",
        bucket="private-report-assets",
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    tenant_id, user_id, report_id = uuid4(), uuid4(), uuid4()
    source_hash = "sha256:" + hashlib.sha256(b"source").hexdigest()
    items = tuple(
        PrivateReportAsset(
            asset_id=uuid4(),
            report_id=report_id,
            tenant_id=tenant_id,
            user_id=user_id,
            visual_id=f"fig-{idx}",
            source_hash=source_hash,
            content_hash="sha256:" + hashlib.sha256(f"img-{idx}".encode()).hexdigest(),
            content_type="image/jpeg",
            payload=f"img-{idx}".encode(),
        )
        for idx in range(5)
    )
    await store.put_assets(items)
    await store.delete_assets(items)
    assert len([m for m, _ in seen_methods if m == "POST"]) == 5
    assert len([m for m, _ in seen_methods if m == "DELETE"]) == 5
