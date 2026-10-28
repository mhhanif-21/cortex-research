"""Verifikasi snapshot global sampai response HTTP dashboard yang terautentikasi."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock
from types import SimpleNamespace
import pytest
from contracts.arxiv_catalog import ARXIV_TAXONOMY
from compute_worker.integration.arxiv_group_counts import ArxivGroupCounts
from compute_worker.service.arxiv_group_snapshot import refresh_group_snapshot
from tests.e2e import seed


@pytest.mark.asyncio
async def test_global_snapshot_reaches_dashboard_without_inflating_account_total(harness):
    """Persistensi snapshot nyata dan HTTP Core mempertahankan domain serta total akun terpisah."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    now = datetime.now(timezone.utc)
    await harness.pool.execute("DELETE FROM arxiv_group_snapshots")
    provider = SimpleNamespace(count_group_announcements=AsyncMock(return_value=
        ArxivGroupCounts(now.date(), 1, {group.key: 1 for group in ARXIV_TAXONOMY})))
    await refresh_group_snapshot(harness.pool, provider, lambda: now)
    response = await harness.core.get('/v1/dashboard/summary', headers=harness.auth_headers(user))
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload['total'] == 0
    assert payload['research_metrics']['total_processed'] == 0
    assert payload['arxiv_global']['total_unique'] == 1
    assert len(payload['arxiv_global']['categories']) == 8
    assert payload['arxiv_global']['categories'][0]['name'] == 'Computer Science'
    provider.count_group_announcements.assert_awaited_once()
