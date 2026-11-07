"""Memverifikasi default dan pengajuan custom memakai admission serta snapshot yang sama."""

from uuid import UUID
import pytest
from tests.e2e import seed
from tests.e2e.test_custom_format_reports_e2e import publish_fixture
from tests.e2e.test_daily_batch_generate_e2e import _prepare, _today
from persistence.format_studio import decode


async def selected_scope(harness):
    """Menyiapkan definisi terbit dan pengaturan nyata untuk pengajuan API."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    await seed.seed_model_routes(harness.pool, tenant, user)
    await seed.seed_settings(harness.pool, tenant, user)
    format_id = await publish_fixture(harness, tenant, user)
    settings = await harness.core.get('/v1/settings', headers=harness.auth_headers(user))
    patched = await harness.core.patch('/v1/settings', headers=harness.auth_headers(user), json={
        'base_version': settings.json()['version'], 'generation_config': {
            **settings.json()['generation_config'], 'default_format': {'kind': 'custom', 'format_id': format_id}}})
    assert patched.status_code == 200, patched.text
    return tenant, user, format_id


async def assert_custom_job(harness, tenant, user, job_id, format_id):
    """Mengecek antrean, snapshot revisi, sumber dan satu debit quota pada database."""
    job = await harness.pool.fetchrow('SELECT job_type,payload_ref FROM job_queue WHERE job_id=$1', UUID(job_id))
    assert job['job_type'] == 'custom_format_report'
    payload = decode(await harness.pool.fetchval('SELECT payload FROM format_studio_commands WHERE id=$1', UUID(job_id)))
    assert payload['format_id'] == format_id and payload['revision'] == 1
    assert payload['specification'] and payload['source_reference'].endswith('v1')
    assert await harness.pool.fetchval('SELECT count(*) FROM report_admissions WHERE tenant_id=$1 AND user_id=$2 AND job_id=$3',
        tenant, user, UUID(job_id)) == 1


@pytest.mark.asyncio
async def test_default_custom_manual_submission_and_archive_guard(harness):
    """Manual baru langsung mengantre custom dan format default tidak dapat diarsipkan."""
    tenant, user, format_id = await selected_scope(harness)
    headers = harness.auth_headers(user, idempotency_key='custom-default-manual-0001')
    response = await harness.core.post('/v1/papers/manual', headers=headers, json={'arxiv_input': '2601.00001'})
    assert response.status_code == 202, response.text
    await assert_custom_job(harness, tenant, user, response.json()['job_id'], format_id)
    archived = await harness.core.delete(f'/v1/report-formats/{format_id}', headers=headers)
    assert archived.status_code == 409, archived.text
    assert await harness.pool.fetchval("SELECT count(*) FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type='report_generation_v2'", tenant, user) == 0


@pytest.mark.asyncio
async def test_explicit_custom_explore_queues_real_custom_snapshot(harness):
    """Explore memilih custom eksplisit tanpa membuat laporan builtin pendahuluan."""
    tenant, user, format_id = await selected_scope(harness)
    headers = harness.auth_headers(user, idempotency_key='custom-explore-selected-0001')
    search = await harness.core.post('/v1/custom-search', headers=headers,
        json={'category_key': 'machine-learning', 'max_results': 1})
    result = await harness.core.post(f"/v1/custom-search/{search.json()['session_id']}/generate", headers=headers,
        json={'selected_candidate_ids': [search.json()['candidates'][0]['candidate_id']],
              'format_id': format_id, 'format_revision': 1})
    assert result.status_code == 200, result.text
    await assert_custom_job(harness, tenant, user, result.json()['generated_papers'][0]['job_id'], format_id)
    replay = await harness.core.post(f"/v1/custom-search/{search.json()['session_id']}/generate", headers=headers,
        json={'selected_candidate_ids': [search.json()['candidates'][0]['candidate_id']],
              'format_id': format_id, 'format_revision': 1})
    assert replay.status_code == 200 and replay.json() == result.json(), replay.text



@pytest.mark.asyncio
async def test_daily_custom_batch_replay_keeps_same_jobs_and_admission(harness):
    """Batch Daily mempertahankan replay dan tidak mendebit ulang pilihan custom."""
    tenant, user, papers = await _prepare(harness)
    format_id = await publish_fixture(harness, tenant, user)
    headers = harness.auth_headers(user, idempotency_key='custom-daily-batch-0001')
    body = {'paper_ids': [str(papers[0][0])], 'format_id': format_id, 'format_revision': 1}
    path = f'/v1/daily-lists/{_today().isoformat()}/generate'
    response = await harness.core.post(path, headers=headers, json=body)
    assert response.status_code == 200, response.text
    replay = await harness.core.post(path, headers=headers, json=body)
    assert replay.status_code == 200 and replay.json() == response.json(), replay.text
    await assert_custom_job(harness, tenant, user, response.json()['generated_papers'][0]['job_id'], format_id)


@pytest.mark.asyncio
async def test_automatic_takeover_uses_custom_default_for_two_distinct_papers(harness):
    """Ambil alih 24 jam menghasilkan dua job custom dengan ID command dan quota berbeda."""
    from tests.e2e.test_autonomous_takeover_e2e import _enqueue_inactivity, _expire_offer_window
    from tests.e2e.support_format_studio import BoundarySources, BoundaryTransport, provider_factory
    from compute_worker.service.format_studio.report_handler import CustomFormatReportJobHandler

    tenant, user, format_id = await selected_scope(harness)
    await seed.seed_settings(harness.pool, tenant, user, generation_config={
        'min_reports': 1, 'max_reports': 2, 'default_format': {'kind': 'custom', 'format_id': format_id}})
    await seed.seed_offered_papers(harness.pool, tenant, user, _today(), ('2601.00001', '2601.00002'))
    await _expire_offer_window(harness, tenant, user, _today())
    boundary = BoundaryTransport()

    async def pool_provider():
        """Mengikat handler produksi pada pool role worker di database pengujian."""
        return harness.worker_pool

    harness.router.register('custom_format_report', CustomFormatReportJobHandler(pool_provider,
        provider_factory=provider_factory(boundary), sources_factory=lambda store: BoundarySources(store=store)))
    scheduled = await harness.pool.execute("""UPDATE job_queue SET next_attempt_at=now()
        WHERE tenant_id=$1 AND user_id=$2 AND job_type='inactivity_autonomous_generation'
          AND status='queued'""", tenant, user)
    if scheduled.endswith('0'):
        await _enqueue_inactivity(harness, tenant, user, _today())
    await harness.drain()
    assert await harness.pool.fetchval("SELECT count(*) FROM reports WHERE tenant_id=$1 AND user_id=$2 AND format_id=$3",
        tenant, user, UUID(format_id)) == 2
    assert await harness.pool.fetchval("SELECT count(*) FROM format_studio_commands WHERE tenant_id=$1 AND user_id=$2 AND kind='report'", tenant, user) == 2
    assert await harness.pool.fetchval("SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND event_type='inactivity_papers_selected'", tenant, user) == 1
