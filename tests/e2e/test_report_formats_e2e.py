"""E2E empat format laporan tambahan melalui HTTP Core, job_queue, dan worker nyata."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from tests.e2e import seed

JAKARTA = ZoneInfo("Asia/Jakarta")

_FORMATS = (
    ("prose_summary_v1", "Prose Summary"),
    ("aspect_matrix_v1", "Aspect Matrix"),
    ("number_facts_v1", "Number Facts"),
    ("critical_review_v1", "Critical Review"),
)


def _today():
    return datetime.now(timezone.utc).astimezone(JAKARTA).date()


async def _prepare(harness, *, status: str = "accepted", arxiv_ids=("2601.00031",)):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    papers = await seed.seed_papers(
        harness.pool, tenant_id, user_id, arxiv_ids, status=status
    )
    return tenant_id, user_id, papers


async def _generate(harness, user_id, paper_id, pipeline_version: str, key: str):
    return await harness.core.post(
        "/v1/reports/generate",
        json={"paper_id": str(paper_id), "pipeline_version": pipeline_version},
        headers=harness.auth_headers(user_id, idempotency_key=key),
    )


@pytest.mark.parametrize("pipeline_version,label", _FORMATS)
@pytest.mark.asyncio
async def test_each_format_generates_a_committed_report(harness, pipeline_version, label):
    tenant_id, user_id, papers = await _prepare(harness)

    response = await _generate(harness, user_id, papers[0], pipeline_version, f"e2e-{pipeline_version}")
    assert response.status_code == 202, response.text

    await harness.drain()

    async with harness.pool.acquire() as conn:
        paper_status = await conn.fetchval("SELECT status::text FROM papers WHERE id=$1", papers[0])
        report = await conn.fetchrow(
            """
            SELECT r.id, r.pipeline_version, a.format_payload, a.rendered_html
            FROM reports r JOIN report_pipeline_artifacts a ON a.report_id = r.id
            WHERE r.paper_id = $1
            """,
            papers[0],
        )
    assert paper_status == "report_ready"
    assert report["pipeline_version"] == pipeline_version
    assert report["format_payload"] is not None
    assert report["rendered_html"] is None

    read = await harness.core.get(
        f"/v1/reports/{report['id']}", headers=harness.auth_headers(user_id)
    )
    assert read.status_code == 200, read.text
    body = read.json()
    assert body["pipeline_version"] == pipeline_version
    assert body["format_label"] == label
    assert body["markdown_content"].strip()
    assert body["html_content"] is None


@pytest.mark.asyncio
async def test_paper_can_hold_multiple_formats_sequentially(harness):
    tenant_id, user_id, papers = await _prepare(harness)

    first = await _generate(harness, user_id, papers[0], "prose_summary_v1", "e2e-multi-prose-0001")
    assert first.status_code == 202, first.text
    await harness.drain()
    second = await _generate(harness, user_id, papers[0], "aspect_matrix_v1", "e2e-multi-matrix")
    assert second.status_code == 202, second.text
    await harness.drain()

    async with harness.pool.acquire() as conn:
        versions = await conn.fetch(
            "SELECT pipeline_version FROM reports WHERE paper_id=$1 ORDER BY pipeline_version",
            papers[0],
        )
    assert [row["pipeline_version"] for row in versions] == ["aspect_matrix_v1", "prose_summary_v1"]

    headers = harness.auth_headers(user_id)
    facets = await harness.core.get("/v1/reports/facets", headers=headers)
    filtered = await harness.core.get(
        "/v1/reports?pipeline_version=prose_summary_v1", headers=headers
    )
    assert facets.status_code == 200, facets.text
    assert {item["pipeline_version"] for item in facets.json()["formats"]} == {
        "prose_summary_v1", "aspect_matrix_v1"
    }
    assert filtered.status_code == 200, filtered.text
    assert len(filtered.json()["items"]) == 1
    assert filtered.json()["items"][0]["pipeline_version"] == "prose_summary_v1"


@pytest.mark.asyncio
async def test_format_list_returns_only_committed_formats_for_owned_paper(harness):
    tenant_id, user_id, papers = await _prepare(harness)
    first = await _generate(harness, user_id, papers[0], "prose_summary_v1", "e2e-list-prose-0001")
    assert first.status_code == 202
    await harness.drain()
    second = await _generate(harness, user_id, papers[0], "aspect_matrix_v1", "e2e-list-matrix-0001")
    assert second.status_code == 202
    await harness.drain()

    response = await harness.core.get(
        f"/v1/papers/{papers[0]}/report-formats", headers=harness.auth_headers(user_id)
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert {item["pipeline_version"] for item in items} == {
        "prose_summary_v1", "aspect_matrix_v1"
    }
    assert all(item["report_id"] and item["format_label"] and item["generated_at"] for item in items)

    report_id = items[0]["report_id"]
    rated = await harness.core.put(
        f"/v1/reports/{report_id}/rating",
        json={"score": 8},
        headers=harness.auth_headers(user_id),
    )
    assert rated.status_code == 200
    reloaded = await harness.core.get(
        f"/v1/reports/{report_id}", headers=harness.auth_headers(user_id)
    )
    assert reloaded.status_code == 200
    assert reloaded.json()["rating"] == 8

    async with harness.pool.acquire() as conn:
        await conn.execute(
            "UPDATE reports SET deleted_at=now() WHERE id=$1", report_id
        )
    after_delete = await harness.core.get(
        f"/v1/papers/{papers[0]}/report-formats", headers=harness.auth_headers(user_id)
    )
    assert after_delete.status_code == 200
    assert len(after_delete.json()["items"]) == 1


@pytest.mark.asyncio
async def test_format_list_hides_papers_from_other_user_and_invalid_ids(harness):
    _, owner_id, papers = await _prepare(harness)
    _, other_id, _ = await _prepare(harness)
    response = await harness.core.get(
        f"/v1/papers/{papers[0]}/report-formats", headers=harness.auth_headers(other_id)
    )
    assert response.status_code == 404

    invalid = await harness.core.get(
        "/v1/papers/not-a-uuid/report-formats", headers=harness.auth_headers(owner_id)
    )
    assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_same_format_repeat_conflicts_after_commit(harness):
    tenant_id, user_id, papers = await _prepare(harness)

    first = await _generate(harness, user_id, papers[0], "prose_summary_v1", "e2e-repeat-prose-1")
    assert first.status_code == 202
    await harness.drain()
    repeat = await _generate(harness, user_id, papers[0], "prose_summary_v1", "e2e-repeat-prose-2")

    assert repeat.status_code == 409


@pytest.mark.asyncio
async def test_generate_without_version_uses_settings_default(harness):
    tenant_id, user_id, papers = await _prepare(harness)
    await seed.seed_settings(
        harness.pool,
        tenant_id,
        user_id,
        generation_config={
            "min_reports": 1,
            "max_reports": 4,
            "default_pipeline_version": "number_facts_v1",
        },
    )

    response = await harness.core.post(
        "/v1/reports/generate",
        json={"paper_id": str(papers[0])},
        headers=harness.auth_headers(user_id, idempotency_key="e2e-default-format-0001"),
    )
    assert response.status_code == 202, response.text
    assert response.json()["pipeline_version"] == "number_facts_v1"

    await harness.drain()

    async with harness.pool.acquire() as conn:
        version = await conn.fetchval(
            "SELECT pipeline_version FROM reports WHERE paper_id=$1", papers[0]
        )
    assert version == "number_facts_v1"


@pytest.mark.asyncio
async def test_triage_accept_uses_settings_default(harness):
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(
        harness.pool,
        tenant_id,
        user_id,
        generation_config={
            "min_reports": 1,
            "max_reports": 4,
            "default_pipeline_version": "critical_review_v1",
        },
        personalization_config={"training_help": True},
    )
    pairs = await seed.seed_offered_papers(
        harness.pool, tenant_id, user_id, _today(), ("2601.00091",)
    )
    paper_id, _ = pairs[0]

    headers = harness.auth_headers(user_id, correlation_id=uuid4())
    headers["Idempotency-Key"] = "triage-format-accept-0001"
    response = await harness.core.post(
        f"/v1/papers/{paper_id}/triage",
        json={"action": "accept", "interest_score": 8},
        headers=headers,
    )
    assert response.status_code == 200, response.text

    await harness.drain()

    async with harness.pool.acquire() as conn:
        version = await conn.fetchval(
            "SELECT pipeline_version FROM reports WHERE paper_id=$1", paper_id
        )
    assert version == "critical_review_v1"
