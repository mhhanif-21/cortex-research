"""Memastikan sesi contoh Studio terpisah dari sesi riset dan tidak dapat digenerasikan."""

from uuid import UUID
import pytest
from tests.e2e import seed
from tests.e2e.test_format_studio_e2e import create_room


@pytest.mark.asyncio
async def test_studio_search_keeps_research_session_and_does_not_exclude_previous_papers(harness):
    """Sesi contoh mengabaikan riwayat riset dan tidak mengonsumsi sesi pengguna."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    await seed.seed_model_routes(harness.pool, tenant, user)
    headers = harness.auth_headers(user)
    research = await harness.core.post('/v1/custom-search', headers=headers,
        json={'category_key': 'machine-learning', 'max_results': 2})
    assert research.status_code == 200, research.text
    room = await create_room(harness, user)
    path = f"/v1/format-studio/rooms/{room['id']}/example-search"
    response = await harness.core.post(path, headers=headers,
        json={'category_key': 'machine-learning', 'max_results': 2})
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result['candidates']) == 2 and result['total_excluded'] == 0
    state = await harness.pool.fetchrow(
        'SELECT purpose,studio_room_id,status FROM custom_search_sessions WHERE id=$1', UUID(result['session_id']))
    assert state['purpose'] == 'studio_example' and str(state['studio_room_id']) == room['id']
    assert await harness.pool.fetchval('SELECT status FROM custom_search_sessions WHERE id=$1',
        UUID(research.json()['session_id'])) == 'active'
    rejected = await harness.core.post(f"/v1/custom-search/{result['session_id']}/generate", headers=headers,
        json={'selected_candidate_ids': [result['candidates'][0]['candidate_id']]})
    assert rejected.status_code == 400, rejected.text
    other_tenant, other_user = seed.new_scope()
    await seed.seed_scope(harness.pool, other_tenant, other_user)
    foreign = await harness.core.post(path, headers=harness.auth_headers(other_user),
        json={'category_key': 'machine-learning', 'max_results': 2})
    assert foreign.status_code == 404


@pytest.mark.asyncio
async def test_studio_results_do_not_enter_research_exclusion_history(harness):
    """Melihat contoh lebih dulu tidak menghilangkan kandidat dari pencarian riset."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    room = await create_room(harness, user)
    headers = harness.auth_headers(user)
    sample = await harness.core.post(f"/v1/format-studio/rooms/{room['id']}/example-search",
        headers=headers, json={'category_key': 'machine-learning', 'max_results': 2})
    assert sample.status_code == 200, sample.text
    research = await harness.core.post('/v1/custom-search', headers=headers,
        json={'category_key': 'machine-learning', 'max_results': 2})
    assert research.status_code == 200, research.text
    assert research.json()['total_excluded'] == 0
    assert {item['arxiv_id'] for item in research.json()['candidates']} == {
        item['arxiv_id'] for item in sample.json()['candidates']}
