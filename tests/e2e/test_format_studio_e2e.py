"""E2E HTTP Core, antrean, worker, checkpoint dan katalog format pada database nyata."""

from uuid import UUID, uuid4
import pytest

from tests.e2e import seed
from tests.e2e.support_format_studio import BoundaryTransport, BoundarySources, provider_factory
from compute_worker.service.format_studio.handler import FormatStudioJobHandler


def register_studio(harness, boundary):
    """Memasang handler produksi dengan pengganti batas jaringan eksternal saja."""
    async def pool_provider():
        """Mengembalikan pool role worker dari harness lintas proses."""
        return harness.worker_pool
    harness.router.register("format_studio", FormatStudioJobHandler(pool_provider,
        provider_factory=provider_factory(boundary), sources_factory=lambda room: BoundarySources(room=room)))


async def create_room(harness, user):
    """Membuat room melalui autentikasi JWT dan repository Core sebenarnya."""
    response = await harness.core.post("/v1/format-studio/rooms", json={"request_id": str(uuid4())}, headers=harness.auth_headers(user))
    assert response.status_code == 201, response.text
    return response.json()


async def send(harness, user, room_id, route, payload=None):
    """Mengirim command berversi dan menunggu antrean terarah hingga selesai."""
    path = f"/v1/format-studio/rooms/{room_id}"
    room = (await harness.core.get(path, headers=harness.auth_headers(user))).json()
    body = {"request_id": str(uuid4()), "expected_version": room["version"]} | (payload or {})
    response = await harness.core.post(path + route, json=body, headers=harness.auth_headers(user))
    assert response.status_code == 202, response.text
    await harness.drain()
    command = await harness.core.get(f"/v1/format-studio/commands/{response.json()['id']}", headers=harness.auth_headers(user))
    assert command.status_code == 200, command.text
    room = await harness.core.get(path, headers=harness.auth_headers(user))
    return room.json(), command.json()


@pytest.mark.asyncio
async def test_chat_preview_quota_continue_summary_publish_and_scope(harness):
    """Kuota berhenti pada penulisan; Continue tidak mengulang rencana dan publikasi memerlukan ringkasan."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    boundary = BoundaryTransport(fail_write_once=True)
    register_studio(harness, boundary)
    room = await create_room(harness, user)
    room, command = await send(harness, user, room["id"], "/examples", {"reference": "2401.00001v1"})
    assert command["status"] == "succeeded"
    room, _ = await send(harness, user, room["id"], "/messages", {"text": "Design a method brief"})
    room, command = await send(harness, user, room["id"], "/messages", {"text": "Try this format"})
    assert command["status"] == "paused" and room["state"] == "paused_quota"
    plans = boundary.calls.count("format-studio-plan@1.0")
    boundary.now += 121
    room, command = await send(harness, user, room["id"], "/continue")
    assert command["status"] == "succeeded" and room["runs"][-1]["status"] == "ready"
    run = room["runs"][-1]
    room_path = f"/v1/format-studio/rooms/{room['id']}"
    headers = harness.auth_headers(user)
    compact = await harness.core.get(room_path, params={"include_documents": "false"}, headers=headers)
    assert compact.status_code == 200 and "document" not in compact.json()["runs"][-1]
    preview = await harness.core.get(f"{room_path}/previews/{run['id']}", headers=headers)
    assert preview.status_code == 200 and preview.json()["document"] == run["document"]
    missing = await harness.core.get(f"{room_path}/previews/{uuid4()}", headers=headers)
    assert missing.status_code == 404
    assert boundary.calls.count("format-studio-plan@1.0") == plans
    assert "sources" not in room and "provider_attempts" not in room["runs"][-1]
    room, _ = await send(harness, user, room["id"], "/summary")
    assert room["state"] == "awaiting_confirmation"
    room, command = await send(harness, user, room["id"], "/publish", {
        "specification_hash": room["summary"]["spec_hash"], "summary_hash": room["summary"]["summary_hash"],
    })
    assert command["status"] == "succeeded" and room["state"] == "published"
    formats = (await harness.core.get("/v1/report-formats", headers=harness.auth_headers(user))).json()["items"]
    assert len(formats) == 6 and formats[-1]["format_id"] == room["id"]
    foreign_tenant, foreign_user = seed.new_scope()
    await seed.seed_scope(harness.pool, foreign_tenant, foreign_user)
    for path in (f"/v1/format-studio/rooms/{room['id']}", f"{room_path}/previews/{run['id']}",
                 f"/v1/format-studio/commands/{command['id']}",
                 f"/v1/report-formats/{room['id']}/revisions/1"):
        assert (await harness.core.get(path, headers=harness.auth_headers(foreign_user))).status_code == 404
    assert (await harness.core.get("/v1/format-studio/rooms")).status_code == 401


@pytest.mark.asyncio
async def test_command_replay_active_conflict_stale_version_and_spec_injection(harness):
    """HTTP menolak request bertabrakan sebelum model bekerja dan replay tetap idempoten."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    boundary = BoundaryTransport()
    register_studio(harness, boundary)
    room = await create_room(harness, user)
    path = f"/v1/format-studio/rooms/{room['id']}/messages"
    body = {"request_id": str(uuid4()), "expected_version": 1, "text": "Design a brief"}
    headers = harness.auth_headers(user)
    first = await harness.core.post(path, json=body, headers=headers)
    replay = await harness.core.post(path, json=body, headers=headers)
    assert first.status_code == replay.status_code == 202 and first.json()["id"] == replay.json()["id"]
    conflict = await harness.core.post(path, json=body | {"text": "Different"}, headers=headers)
    assert conflict.status_code == 409
    busy = await harness.core.post(path, json=body | {"request_id": str(uuid4())}, headers=headers)
    assert busy.status_code == 409
    injected = await harness.core.post(path, json=body | {"specification": {}}, headers=headers)
    assert injected.status_code == 422
    assert boundary.calls == []
    await harness.drain()
    stale = await harness.core.post(path, json=body | {"request_id": str(uuid4())}, headers=headers)
    assert stale.status_code == 409
