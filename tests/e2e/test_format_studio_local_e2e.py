"""Integrasi API lokal Studio dengan penyimpanan nyata dan provider boundary terisolasi."""

from uuid import uuid4
import httpx
import pytest
from compute_worker.service.format_studio.local_api import create_local_app
from compute_worker.service.format_studio.conversation import StudioConversation
from compute_worker.service.format_studio.storage import StudioStore


@pytest.mark.asyncio
async def test_local_chat_api_persists_room_and_forbids_specification_injection(tmp_path):
    """API menerima chat, menolak backdoor spesifikasi dan memulihkan room sesudah restart."""
    store = StudioStore(tmp_path)
    service = StudioConversation(store, None, None)
    owner = str(uuid4())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_local_app(service, owner)), base_url="http://localhost") as client:
        created = await client.post("/rooms")
        assert created.status_code == 201
        room = created.json()
        injection = await client.post(f'/rooms/{room["id"]}/messages', json={
            "text": "Try this", "request_id": str(uuid4()), "specification": {"name": "Bypass"},
        })
        assert injection.status_code == 422
    restarted = StudioConversation(StudioStore(tmp_path), None, None)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_local_app(restarted, owner)), base_url="http://localhost") as client:
        restored = await client.get(f'/rooms/{room["id"]}')
        assert restored.status_code == 200
        assert restored.json()["messages"] == [] and restored.json()["specification"] is None
