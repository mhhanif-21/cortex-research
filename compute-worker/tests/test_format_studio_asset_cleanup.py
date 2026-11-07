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
