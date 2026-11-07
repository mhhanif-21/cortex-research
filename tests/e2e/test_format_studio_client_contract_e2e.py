"""Memverifikasi kontrak pemulihan client Studio dengan database dan worker nyata."""

from uuid import uuid4, UUID
import pytest
from tests.e2e import seed
from tests.e2e.support_format_studio import BoundaryTransport
from tests.e2e.test_format_studio_e2e import create_room, register_studio, send


@pytest.mark.asyncio
async def test_reload_recovers_queued_command_and_stable_message_identity(harness):
    """Reload menemukan command sebelum checkpoint berubah dan ID pesan tetap stabil."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    register_studio(harness, BoundaryTransport())
    room = await create_room(harness, user)
    await harness.pool.execute("""UPDATE format_studio_rooms SET state_json=jsonb_set(state_json,'{messages}',
        '[{"role":"assistant","text":"Earlier history"}]'::jsonb) WHERE id=$1""", UUID(room['id']))
    path = f"/v1/format-studio/rooms/{room['id']}"
    headers = harness.auth_headers(user)
    response = await harness.core.post(path + "/messages", headers=headers, json={
        "request_id": str(uuid4()), "expected_version": room["version"], "text": "Design a method brief",
    })
    assert response.status_code == 202, response.text
    queued = await harness.core.get(path, headers=headers)
    assert queued.status_code == 200, queued.text
    assert queued.json()["version"] == room["version"]
    assert queued.json()["active_command"]["id"] == response.json()["id"]
    assert not queued.json()["capabilities"]["can_message"]
    assert "payload" not in queued.json()["active_command"]
    await harness.drain()
    first = (await harness.core.get(path, headers=headers)).json()
    second = (await harness.core.get(path, headers=headers)).json()
    assert first["active_command"] is None
    assert first["messages"] == second["messages"]
    assert len({message["id"] for message in first["messages"]}) == len(first["messages"])
    assert first["messages"][0].get("created_at") is None
    assert all(message.get("created_at") for message in first["messages"][1:])
    assert "sources" not in first and "provider_health" not in first


@pytest.mark.asyncio
async def test_metadata_and_compact_preview_preserve_current_batch_and_scope(harness):
    """Memisahkan metadata contoh, batch terkini dan dokumen tanpa membocorkan sumber."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    register_studio(harness, BoundaryTransport())
    room = await create_room(harness, user)
    room, _ = await send(harness, user, room["id"], "/examples", {"reference": "2401.00001v1"})
    assert room["example_details"][0]["reference"] == "2401.00001v1"
    assert room["example_details"][0]["title"]
    room, _ = await send(harness, user, room["id"], "/messages", {"text": "Design a method brief"})
    room, _ = await send(harness, user, room["id"], "/messages", {"text": "Try this format"})
    path = f"/v1/format-studio/rooms/{room['id']}"
    headers = harness.auth_headers(user)
    compact = await harness.core.get(path, params={"include_documents": False}, headers=headers)
    assert compact.status_code == 200, compact.text
    payload = compact.json()
    assert payload["preview_run_ids"] == room["preview_run_ids"]
    assert payload["preview_run_ids"]
    assert all("document" not in run for run in payload["runs"])
    run_id = payload["preview_run_ids"][-1]
    preview_path = f"{path}/previews/{run_id}"
    preview = await harness.core.get(preview_path, headers=headers)
    assert preview.status_code == 200 and preview.json()["document"]
    foreign_tenant, foreign_user = seed.new_scope()
    await seed.seed_scope(harness.pool, foreign_tenant, foreign_user)
    assert (await harness.core.get(preview_path, headers=harness.auth_headers(foreign_user))).status_code == 404
    assert (await harness.core.get(f"{path}/previews/{uuid4()}", headers=headers)).status_code == 404
