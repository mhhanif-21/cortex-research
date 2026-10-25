"""E2E katalog Explore: kategori lintas domain, alias, dan kategori live yang baru."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from compute_worker.domain.job import Job, JobStatus
from compute_worker.service.daily_discovery_repository import AsyncpgDailyDiscoveryRepository
from core_service.infrastructure import category_catalog_runtime as catalog
from tests.e2e import seed


@pytest.mark.asyncio
async def test_every_offered_category_can_start_search_without_legacy_allowlist(harness):
    """Seluruh kategori yang dikirim endpoint katalog dapat dipakai pada endpoint pencarian."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    headers = harness.auth_headers(user)
    response = await harness.core.get("/v1/settings/categories/catalog", headers=headers)
    assert response.status_code == 200
    for group in response.json()["groups"]:
        for item in group["subcategories"]:
            search = await harness.core.post("/v1/custom-search", headers=headers,
                json={"category_key": item["key"], "max_results": 1})
            assert search.status_code == 200, (item, search.text)
            assert search.json()["categories"] == [
                {"category_key": item["key"], "category_name": item["name"]},
            ]


@pytest.mark.asyncio
async def test_live_new_category_flows_through_catalog_selection_search_and_worker(harness, monkeypatch):
    """Kategori baru memakai key/kode yang sama dari UI hingga metadata slot worker."""
    html = '''<h2 class="accordion-head" id="accordion-head-grp_computer-science">
      <span class="accordion-caret" aria-hidden="true"></span>Computer Science</button>
      <h4>cs.FX <span>(Future Category)</span></h4>'''
    monkeypatch.setattr(catalog, "_fetch_taxonomy_html", lambda _url: html)
    catalog.reset_arxiv_catalog_cache()
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    await seed.seed_settings(harness.pool, tenant, user)
    headers = harness.auth_headers(user)
    response = await harness.core.get("/v1/settings/categories/catalog", headers=headers)
    assert response.json()["groups"][0]["subcategories"][0]["key"] == "cs-fx"
    selected = await harness.core.put("/v1/settings/categories/selection", headers=headers,
        json={"subcategory_keys": ["cs-fx"]})
    assert selected.status_code == 204, selected.text
    # Pemilihan ulang tidak boleh mengarsipkan kategori dinamis sebagai legacy unknown.
    selected = await harness.core.put("/v1/settings/categories/selection", headers=headers,
        json={"subcategory_keys": ["cs-fx"]})
    assert selected.status_code == 204, selected.text
    assert await harness.pool.fetchval(
        "SELECT count(*) FROM categories WHERE tenant_id=$1 AND user_id=$2", tenant, user,
    ) == 1
    search = await harness.core.post("/v1/custom-search", headers=headers,
        json={"category_key": "cs.FX, cs-fx", "max_results": 1})
    assert search.status_code == 200, search.text
    assert search.json()["category_key"] == "cs-fx"
    job = Job(job_id=uuid4(), tenant_id=tenant, user_id=user, job_type="daily_fetch",
        status=JobStatus.RUNNING, correlation_id=uuid4(), business_key="catalog-check",
        created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    slots, _ = await AsyncpgDailyDiscoveryRepository(harness.pool).discovery_context(job)
    assert len(slots) == 1
    assert (slots[0].category_key, slots[0].arxiv_category) == ("cs-fx", "cs.FX")


@pytest.mark.asyncio
async def test_unknown_and_empty_categories_do_not_persist_search_sessions(harness):
    """Input invalid tidak menghasilkan sesi setengah jadi pada database nyata."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    for value, status in (("unknown", 400), ("ai,,nlp", 422), ("ai,unknown", 400)):
        response = await harness.core.post("/v1/custom-search", headers=harness.auth_headers(user),
            json={"category_key": value, "max_results": 1})
        assert response.status_code == status, (value, response.text)
    assert await harness.pool.fetchval(
        "SELECT count(*) FROM custom_search_sessions WHERE tenant_id=$1 AND user_id=$2", tenant, user,
    ) == 0
