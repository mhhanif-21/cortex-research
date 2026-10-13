"""E2E katalog kategori sistem: sumber dinamis, seleksi lintas domain, dan migrasi."""

from __future__ import annotations

from uuid import uuid4

import pytest

import core_service.infrastructure.category_catalog_runtime as catalog_runtime
from tests.e2e import seed


_DYNAMIC_HTML = """
<h2 class="accordion-head" id="accordion-head-grp_computer-science">
  <button type="button" class="accordion-toggle" aria-expanded="false">
    <span class="accordion-caret" aria-hidden="true"></span>
    Computer Science
  </button>
</h2>
<div class="accordion-body" id="accordion-panel-grp_computer-science">
  <div class="columns divided">
    <h4>cs.AI <span>(Artificial Intelligence)</span></h4>
  </div>
  <div class="columns divided">
    <h4>cs.LG <span>(Machine Learning)</span></h4>
  </div>
</div>
<h2 class="accordion-head" id="accordion-head-grp_physics">
  <button type="button" class="accordion-toggle" aria-expanded="false">
    <span class="accordion-caret" aria-hidden="true"></span>
    Physics
  </button>
</h2>
<div class="accordion-body" id="accordion-panel-grp_physics">
  <div class="columns divided">
    <h4>physics.optics <span>(Optics)</span></h4>
  </div>
</div>
"""


def _subcategory_keys(payload: dict) -> set[str]:
    return {
        subcategory["key"]
        for group in payload["groups"]
        for subcategory in group["subcategories"]
    }


@pytest.mark.asyncio
async def test_catalog_endpoint_uses_dynamic_source_with_curated_fallback(harness, monkeypatch):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)

    catalog_runtime.reset_arxiv_catalog_cache()
    monkeypatch.setattr(catalog_runtime, "_fetch_taxonomy_html", lambda url: _DYNAMIC_HTML)
    dynamic = await harness.core.get(
        "/v1/settings/categories/catalog", headers=harness.auth_headers(user_id)
    )
    assert dynamic.status_code == 200, dynamic.text
    payload = dynamic.json()
    assert payload["source"] == "arxiv_live"
    assert {group["key"] for group in payload["groups"]} == {"computer-science", "physics"}
    assert {"ai", "machine-learning", "physics-optics"} <= _subcategory_keys(payload)

    catalog_runtime.reset_arxiv_catalog_cache()

    def _offline(url: str) -> str:
        raise OSError("catalog source unavailable")

    monkeypatch.setattr(catalog_runtime, "_fetch_taxonomy_html", _offline)
    fallback = await harness.core.get(
        "/v1/settings/categories/catalog", headers=harness.auth_headers(user_id)
    )
    assert fallback.status_code == 200, fallback.text
    fallback_payload = fallback.json()
    assert fallback_payload["source"] == "curated"
    assert {"physics-optics", "q-fin-st", "q-bio-nc", "stat-ap", "econ-em"} <= _subcategory_keys(
        fallback_payload
    )
    catalog_runtime.reset_arxiv_catalog_cache()


@pytest.mark.asyncio
async def test_selection_persists_cross_domain_subcategories_and_rejects_excess(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    headers = harness.auth_headers(user_id)
    selected = ["physics-optics", "q-fin-st", "q-bio-nc", "stat-ap", "econ-em"]

    response = await harness.core.put(
        "/v1/settings/categories/selection",
        json={"subcategory_keys": selected},
        headers=headers,
    )
    assert response.status_code == 204, response.text

    snapshot = await harness.core.get("/v1/settings/configuration", headers=headers)
    assert snapshot.status_code == 200, snapshot.text
    payload = snapshot.json()
    assert [slot["rank"] for slot in payload["topic_slots"]] == [1, 2, 3, 4, 5]
    assert all(slot["is_active"] for slot in payload["topic_slots"])
    assert {category["name"] for category in payload["categories"]} == {
        "Optics",
        "Statistical Finance",
        "Neurons and Cognition",
        "Applications",
        "Econometrics",
    }

    eleven = selected + [
        "ai",
        "machine-learning",
        "nlp",
        "computer-vision",
        "information-retrieval",
        "statistical-ml",
    ]
    rejected = await harness.core.put(
        "/v1/settings/categories/selection",
        json={"subcategory_keys": eleven},
        headers=headers,
    )
    assert rejected.status_code == 422, rejected.text
    assert await harness.pool.fetchval(
        "SELECT count(*) FROM topic_slots WHERE tenant_id=$1 AND user_id=$2 AND is_active",
        tenant_id,
        user_id,
    ) == 5

    unknown = await harness.core.put(
        "/v1/settings/categories/selection",
        json={"subcategory_keys": ["totally-unknown-subcategory"]},
        headers=headers,
    )
    assert unknown.status_code == 422, unknown.text
    assert unknown.json()["error"]["code"] == "validation_error"


@pytest.mark.asyncio
async def test_selection_migrates_legacy_free_text_categories_with_audit(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    async with harness.pool.acquire() as connection:
        for rank, name in enumerate(("Machine Learning", "RAG", "My Random Topic"), start=1):
            category_id = uuid4()
            await connection.execute(
                "INSERT INTO categories(id,tenant_id,user_id,name) VALUES($1,$2,$3,$4)",
                category_id,
                tenant_id,
                user_id,
                name,
            )
            await connection.execute(
                """INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank,is_active)
                   VALUES($1,$2,$3,$4,$5,true)""",
                uuid4(),
                tenant_id,
                user_id,
                category_id,
                rank,
            )

    response = await harness.core.put(
        "/v1/settings/categories/selection",
        json={"subcategory_keys": ["physics-optics", "stat-ap"]},
        headers=harness.auth_headers(user_id),
    )
    assert response.status_code == 204, response.text

    rows = {
        row["name"]: row
        for row in await harness.pool.fetch(
            "SELECT name, archived_at, is_locked FROM categories WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
    }
    assert rows["Machine Learning"]["archived_at"] is None
    assert rows["Machine Learning"]["is_locked"] is True
    assert rows["Information Retrieval"]["archived_at"] is None
    assert rows["My Random Topic"]["archived_at"] is not None
    events = await harness.pool.fetch(
        "SELECT event_type FROM audit_log WHERE tenant_id=$1 AND user_id=$2", tenant_id, user_id
    )
    assert {row["event_type"] for row in events} == {
        "category_legacy_migrated",
        "category_legacy_archived",
    }
    active = await harness.pool.fetch(
        """SELECT category.name FROM topic_slots slot
           JOIN categories category ON category.id=slot.category_id
           WHERE slot.tenant_id=$1 AND slot.user_id=$2 AND slot.is_active
           ORDER BY slot.rank""",
        tenant_id,
        user_id,
    )
    assert [row["name"] for row in active] == ["Optics", "Applications"]
