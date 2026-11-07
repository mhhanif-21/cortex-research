"""Memastikan perubahan nama tidak mengulang preview maupun mengubah revisi laporan lama."""

from uuid import UUID
import pytest
from tests.e2e import seed
from tests.e2e.support_format_studio import BoundaryTransport
from tests.e2e.test_format_studio_e2e import create_room, register_studio, send


@pytest.mark.asyncio
async def test_rename_preserves_preview_and_creates_immutable_publication_revision(harness):
    """Nama baru memerlukan persetujuan baru tanpa memakai panggilan model tambahan."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    boundary = BoundaryTransport()
    register_studio(harness, boundary)
    room = await create_room(harness, user)
    room, _ = await send(harness, user, room['id'], '/examples', {'reference': '2401.00001v1'})
    room, _ = await send(harness, user, room['id'], '/messages', {'text': 'Design a brief'})
    room, _ = await send(harness, user, room['id'], '/messages', {'text': 'Try this format'})
    room, _ = await send(harness, user, room['id'], '/summary')
    old_name = room['specification']['name']
    room, command = await send(harness, user, room['id'], '/publish', {
        'specification_hash': room['summary']['spec_hash'], 'summary_hash': room['summary']['summary_hash']})
    assert command['status'] == 'succeeded'
    old_revision = room['published']['revision']
    runs = room['preview_run_ids']
    calls = len(boundary.calls)
    renamed = await harness.core.put(f"/v1/format-studio/rooms/{room['id']}/name",
        headers=harness.auth_headers(user), json={'expected_version': room['version'], 'name': 'My concise brief'})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()['summary'] is None and renamed.json()['preview_run_ids'] == runs
    assert len(boundary.calls) == calls
    room, _ = await send(harness, user, room['id'], '/summary')
    assert 'My concise brief' in room['summary']['text']
    room, command = await send(harness, user, room['id'], '/publish', {
        'specification_hash': room['summary']['spec_hash'], 'summary_hash': room['summary']['summary_hash']})
    assert command['status'] == 'succeeded', command
    assert room['published']['revision'] > old_revision
    previous = await harness.core.get(f"/v1/report-formats/{room['id']}/revisions/{old_revision}",
        headers=harness.auth_headers(user))
    assert previous.json()['name'] == old_name
    assert room['specification']['name'] == 'My concise brief'
    assert await harness.pool.fetchval('SELECT latest_revision FROM report_formats WHERE id=$1', UUID(room['id'])) == room['published']['revision']
