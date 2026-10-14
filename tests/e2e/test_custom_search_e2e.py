"""E2E laporan custom search: pencarian kategori, generate, skip, dan exclusion."""

from __future__ import annotations

import pytest

from tests.e2e import fakes, seed


async def _prepare(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    return tenant_id, user_id


async def _search(harness, user_id, category_key: str, max_results: int):
    return await harness.core.post(
        "/v1/custom-search",
        json={"category_key": category_key, "max_results": max_results},
        headers=harness.auth_headers(user_id),
    )


async def _generate(harness, user_id, session_id: str, candidate_ids: list[str]):
    return await harness.core.post(
        f"/v1/custom-search/{session_id}/generate",
        json={"selected_candidate_ids": candidate_ids},
        headers=harness.auth_headers(user_id, idempotency_key="e2e-custom-0001"),
    )


@pytest.mark.asyncio
async def test_search_and_generate_produces_reports(harness):
    """Pencarian kategori lalu generate menghasilkan report untuk tiap kandidat."""

    tenant_id, user_id = await _prepare(harness)

    search = await _search(harness, user_id, "machine-learning", 2)
    assert search.status_code == 200, search.text
    body = search.json()
    assert len(body["candidates"]) == 2
    candidate_ids = [c["candidate_id"] for c in body["candidates"]]

    generate = await _generate(harness, user_id, body["session_id"], candidate_ids)
    assert generate.status_code == 200, generate.text
    assert generate.json()["generated_count"] == 2
    replay = await _generate(harness, user_id, body["session_id"], candidate_ids)
    assert replay.status_code == 200, replay.text
    assert replay.json()["generated_papers"] == generate.json()["generated_papers"]
    quota_units = await harness.pool.fetchval(
        """SELECT COALESCE(sum(units),0) FROM quota_usage_log
           WHERE tenant_id=$1 AND user_id=$2 AND capability='custom-search-report-generation'""",
        tenant_id, user_id,
    )
    assert quota_units == 2

    async with harness.pool.acquire() as conn:
        await conn.execute(
            "UPDATE job_queue SET next_attempt_at=now() WHERE job_type='report_generation_v2'"
        )

    await harness.drain()

    async with harness.pool.acquire() as conn:
        ready = await conn.fetchval(
            "SELECT count(*) FROM reports WHERE tenant_id=$1 AND user_id=$2", tenant_id, user_id
        )
        session_status = await conn.fetchval(
            "SELECT status FROM custom_search_sessions WHERE id=$1", body["session_id"]
        )

    assert ready == 2
    assert session_status == "completed"


@pytest.mark.asyncio
async def test_unselected_candidate_is_skipped_and_excluded(harness):
    """Kandidat yang tidak dipilih ditandai skip dan masuk exclusion."""

    tenant_id, user_id = await _prepare(harness)

    search = await _search(harness, user_id, "machine-learning", 2)
    body = search.json()
    selected = body["candidates"][0]["candidate_id"]

    generate = await _generate(harness, user_id, body["session_id"], [selected])
    assert generate.status_code == 200, generate.text
    assert generate.json()["generated_count"] == 1
    assert generate.json()["skipped_count"] == 1

    async with harness.pool.acquire() as conn:
        exclusions = await conn.fetchval(
            "SELECT count(*) FROM exclusions WHERE tenant_id=$1 AND user_id=$2 AND reason='custom_search_skipped'",
            tenant_id,
            user_id,
        )
        actions = await conn.fetch(
            "SELECT user_action FROM custom_search_candidates ORDER BY search_rank"
        )
        decisions = await conn.fetch(
            """SELECT candidate.decision,candidate.decision_actor,p.decision AS paper_decision,
                      p.decision_actor AS paper_actor
               FROM custom_search_candidates candidate
               JOIN papers p ON p.tenant_id=candidate.tenant_id AND p.user_id=candidate.user_id
                 AND p.arxiv_id=candidate.arxiv_id AND p.source_revision=candidate.source_revision
               ORDER BY candidate.search_rank"""
        )

    assert exclusions == 1
    assert {row["user_action"] for row in actions} == {"selected", "skipped"}
    assert {(row["decision"], row["decision_actor"], row["paper_decision"], row["paper_actor"])
            for row in decisions} == {
        ("selected", "user", "selected", "user"),
        ("rejected", "user", "rejected", "user"),
    }


@pytest.mark.asyncio
async def test_repeated_search_excludes_seen_candidates(harness):
    """Pencarian ulang mengecualikan kandidat yang sudah pernah ditampilkan."""

    tenant_id, user_id = await _prepare(harness)
    harness.set_arxiv_adapter(fakes.FakeArxivMetadataAdapter(search_results=2))

    first = await _search(harness, user_id, "nlp", 2)
    assert len(first.json()["candidates"]) == 2

    second = await _search(harness, user_id, "nlp", 2)
    body = second.json()
    assert body["candidates"] == []
    assert body["total_excluded"] == 2


@pytest.mark.asyncio
async def test_max_results_bounds_candidate_count(harness):
    """max_results membatasi jumlah kandidat yang dikembalikan."""

    tenant_id, user_id = await _prepare(harness)

    search = await _search(harness, user_id, "computer-vision", 1)
    assert search.status_code == 200, search.text
    assert len(search.json()["candidates"]) == 1
