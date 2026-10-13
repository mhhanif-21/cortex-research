"""E2E pratinjau manual arXiv: terjemahan, daftar versi, exclusion, dan error rapi."""

from __future__ import annotations

from uuid import uuid4

import pytest

from tests.e2e import fakes, seed


async def _prepare(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    return tenant_id, user_id


async def _preview(harness, user_id, arxiv_input):
    return await harness.core.post(
        "/v1/papers/preview",
        json={"arxiv_input": arxiv_input},
        headers=harness.auth_headers(user_id),
    )


@pytest.mark.asyncio
async def test_preview_includes_translation_and_version_options(harness, monkeypatch):
    """Pratinjau memuat abstrak terjemahan dan daftar versi yang dapat dipilih."""

    tenant_id, user_id = await _prepare(harness)
    import core_service.infrastructure.translator as translator_module

    async def fake_translate(texts, **kwargs):
        return [f"[id] {text}" for text in texts]

    monkeypatch.setattr(translator_module, "translate_abstracts", fake_translate)

    response = await _preview(harness, user_id, "2601.00021v2")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["abstract_id"] == "[id] A deterministic abstract for end-to-end coverage."
    assert body["translation_status"] == "azure_translate"
    assert body["revision"] == "v2"
    assert body["version_options"]
    resolved = [option for option in body["version_options"] if option["is_resolved"]]
    assert len(resolved) == 1 and resolved[0]["revision"] == "v2"


@pytest.mark.asyncio
async def test_preview_degrades_to_pending_without_provider(harness, monkeypatch):
    """Tanpa hasil terjemahan valid, pratinjau menampilkan abstrak Inggris dan status pending."""

    tenant_id, user_id = await _prepare(harness)
    import core_service.infrastructure.translator as translator_module

    async def failing_translate(texts, **kwargs):
        return [None] * len(texts)

    monkeypatch.setattr(translator_module, "translate_abstracts", failing_translate)

    response = await _preview(harness, user_id, "2601.00022")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["abstract_id"] is None
    assert body["translation_status"] == "translation_pending"
    assert body["abstract_en"] == "A deterministic abstract for end-to-end coverage."


@pytest.mark.asyncio
async def test_preview_rejects_invalid_identifier(harness):
    """Identifier tidak valid gagal rapi dengan status validasi tanpa menyentuh arxiv."""

    tenant_id, user_id = await _prepare(harness)

    response = await _preview(harness, user_id, "bukan-id-arxiv")

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_preview_not_found_returns_404(harness):
    """Paper yang tidak ditemukan menghasilkan 404 tanpa menulis data apa pun."""

    tenant_id, user_id = await _prepare(harness)
    harness.set_arxiv_adapter(fakes.FakeArxivMetadataAdapter(not_found=True))

    response = await _preview(harness, user_id, "2601.99998")

    assert response.status_code == 404, response.text
    async with harness.pool.acquire() as conn:
        papers = await conn.fetchval("SELECT count(*) FROM papers")
    assert papers == 0


@pytest.mark.asyncio
async def test_preview_marks_excluded_paper(harness):
    """Paper yang masuk daftar pengecualian ditandai excluded pada pratinjau."""

    tenant_id, user_id = await _prepare(harness)
    paper_id = uuid4()
    async with harness.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO papers
               (id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,status,abstract_hash)
               VALUES($1,$2,$3,'2601.00023','v1','Excluded paper','["Cortex Tester"]'::jsonb,
                      'Excluded abstract','deferred',$4)""",
            paper_id,
            tenant_id,
            user_id,
            "sha256:excluded",
        )
        await conn.execute(
            "INSERT INTO exclusions(id,tenant_id,user_id,paper_id,reason) VALUES($1,$2,$3,$4,'user_rejected')",
            uuid4(),
            tenant_id,
            user_id,
            paper_id,
        )

    response = await _preview(harness, user_id, "2601.00023")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["existing_status"] == "excluded"
    assert body["paper_id"] == str(paper_id)
    assert body["abstract_en"] == "A deterministic abstract for end-to-end coverage."
