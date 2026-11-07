"""Memastikan penghapusan contoh aktif aman terhadap konflik dan mempertahankan sumber."""

from uuid import UUID, uuid4
import pytest
from tests.e2e import seed
from tests.e2e.support_format_studio import BoundaryTransport
from tests.e2e.test_format_studio_e2e import create_room, register_studio, send


@pytest.mark.asyncio
async def test_remove_example_rejects_busy_stale_and_preserves_source_history(harness):
    """Penghapusan idempoten mengubah pilihan aktif tanpa menghilangkan sumber historis."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    register_studio(harness, BoundaryTransport())
    room = await create_room(harness, user)
    room, _ = await send(harness, user, room['id'], '/examples', {'reference': '2401.00001v1'})
    path = f"/v1/format-studio/rooms/{room['id']}"
    headers = harness.auth_headers(user)
    remove = path + '/examples/2401.00001v1'
    stale = await harness.core.delete(remove, params={'expected_version': 1}, headers=headers)
    assert stale.status_code == 409
    accepted = await harness.core.post(path + '/messages', headers=headers,
        json={'request_id': str(uuid4()), 'expected_version': room['version'], 'text': 'Design a brief'})
    assert accepted.status_code == 202
    busy = await harness.core.delete(remove, params={'expected_version': room['version']}, headers=headers)
    assert busy.status_code == 409
    await harness.drain()
    room = (await harness.core.get(path, headers=headers)).json()
    removed = await harness.core.delete(remove, params={'expected_version': room['version']}, headers=headers)
    assert removed.status_code == 200, removed.text
    assert removed.json()['examples'] == [] and removed.json()['summary'] is None
    replay = await harness.core.delete(remove, params={'expected_version': room['version']}, headers=headers)
    assert replay.status_code == 200 and replay.json()['version'] == removed.json()['version']
    retained = await harness.pool.fetchval("SELECT state_json->'sources' FROM format_studio_rooms WHERE id=$1", UUID(room['id']))
    assert '2401.00001v1' in str(retained)
    other_tenant, other_user = seed.new_scope()
    await seed.seed_scope(harness.pool, other_tenant, other_user)
    foreign = await harness.core.delete(remove, params={'expected_version': 1}, headers=harness.auth_headers(other_user))
    assert foreign.status_code == 404
