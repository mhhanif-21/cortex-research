"""Verifikasi batas attachment arXiv dan cache sumber lokal tanpa provider nyata."""

import json
from uuid import uuid4
import pytest
from compute_worker.service.format_studio.sources import StudioSources
from compute_worker.service.format_studio.storage import StudioStore
from compute_worker.service.format_studio.conversation import StudioConversation
from support_format_studio import SOURCE, FixtureProvider


@pytest.mark.asyncio
async def test_cached_reference_is_reused_and_attachment_is_deduplicated(tmp_path):
    """Menempel ulang ID sama tidak menggandakan contoh atau men-submit paper biasa."""
    store = StudioStore(tmp_path)
    store.artifacts.put_immutable(key=f'sources/{SOURCE["id"]}.json', payload=json.dumps(SOURCE).encode(),
                                 content_type="application/json", metadata={})
    sources = StudioSources(store)
    room = store.create(str(uuid4()))
    service = StudioConversation(store, sources, FixtureProvider())
    await service.attach(room["owner_id"], room["id"], SOURCE["id"])
    restored = await service.attach(room["owner_id"], room["id"], SOURCE["id"])
    assert restored["examples"] == [SOURCE["id"]]
    assert restored["runs"] == {}


@pytest.mark.asyncio
async def test_foreign_url_is_rejected_before_acquisition(tmp_path):
    """Menolak URL umum tanpa melakukan akses jaringan."""
    with pytest.raises(ValueError):
        await StudioSources(StudioStore(tmp_path)).attach("https://example.org/paper")


@pytest.mark.asyncio
async def test_three_examples_allow_duplicate_but_reject_fourth_before_network(tmp_path):
    """Batas contoh tidak menolak duplikat sah dan tidak mengambil sumber keempat."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room["examples"] = ["2401.00001v1", "2402.00002v1", "2403.00003v1"]
    store.save(room)
    service = StudioConversation(store, StudioSources(store), FixtureProvider())
    duplicate = await service.attach(room["owner_id"], room["id"], "2401.00001")
    assert len(duplicate["examples"]) == 3
    with pytest.raises(ValueError, match="at most three"):
        await service.attach(room["owner_id"], room["id"], "2404.00004v1")
