"""E2E filter dan pagination pustaka laporan melalui HTTP Core dan PostgreSQL nyata."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from contracts.arxiv_catalog import ARXIV_TAXONOMY
from tests.e2e import seed


async def _seed_report(
    harness,
    tenant_id,
    user_id,
    *,
    title: str,
    markdown: str,
    generated_at: datetime,
    tags: tuple[tuple[str, str], ...] = (),
    rating: int | None = None,
) -> str:
    """Menyisipkan satu laporan siap baca beserta tag dan rating opsional."""

    paper, job, report = uuid4(), uuid4(), uuid4()
    async with harness.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO papers
            (id,tenant_id,user_id,arxiv_id,source_revision,title,abstract_en,published_at,status)
            VALUES($1,$2,$3,$4,'v1',$5,'abstract',$6,'report_ready')""",
            paper, tenant_id, user_id, f"2602.{uuid4().int % 100000:05d}", title, generated_at,
        )
        await conn.execute(
            """INSERT INTO job_queue
            (job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status,correlation_id)
            VALUES($1,$2,$3,'report_generation_v2','report:html_single_paper_v2:' || $4::text,$5,'2.0','succeeded',$6)""",
            job, tenant_id, user_id, str(paper), f"e2e-filter-{report}", uuid4(),
        )
        await conn.execute(
            """INSERT INTO reports
            (id,tenant_id,user_id,paper_id,job_id,content_markdown,status,generated_at,pipeline_version)
            VALUES($1,$2,$3,$4,$5,$6,'report_ready',$7,'html_single_paper_v2')""",
            report, tenant_id, user_id, paper, job, markdown, generated_at,
        )
        await conn.execute(
            """INSERT INTO report_pipeline_artifacts
            (id,report_id,tenant_id,user_id,job_id,run_id,pipeline_version,graph_version,source_hash,
             normalized_paper_json,content_plan_json,structure_plan_json,section_bodies_json,quality_result_json,
             provider_summary_json,signal_json,checkpoint_json,provenance_json,rendered_html,rendered_html_hash)
            VALUES($1,$2,$3,$4,$5,$6,'html_single_paper_v2','graph-v1','sha256:test',
             '{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,'{}'::jsonb,
             '<article>safe</article>',$7)""",
            uuid4(), report, tenant_id, user_id, job, uuid4(), "sha256:" + "b" * 64,
        )
        for dimension, code in tags:
            await conn.execute(
                """INSERT INTO report_contribution_tags(id,tenant_id,user_id,report_id,dimension,tag_code)
                VALUES($1,$2,$3,$4,$5,$6)""",
                uuid4(), tenant_id, user_id, report, dimension, code,
            )
        if rating is not None:
            await conn.execute(
                "INSERT INTO ratings(id,tenant_id,user_id,report_id,score) VALUES($1,$2,$3,$4,$5)",
                uuid4(), tenant_id, user_id, report, rating,
            )
    return str(report)


@pytest.mark.asyncio
async def test_library_filters_and_cursor_pagination_are_stable(harness):
    """Filter gabungan lintas halaman cursor tidak menduplikasi atau menghilangkan item."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)

    matching: set[str] = set()
    for index in range(5):
        matching.add(
            await _seed_report(
                harness, tenant_id, user_id,
                title=f"Retrieval report {index}",
                markdown=f"# Retrieval report {index}\n\nBody text.",
                generated_at=datetime(2026, 6, index + 1, tzinfo=timezone.utc),
                tags=(("category", "ml"), ("relevance", "retrieval"), ("contribution_type", "method")),
                rating=8 + (index % 2),
            )
        )
    title_only = await _seed_report(
        harness, tenant_id, user_id,
        title="Distinct keyword heading",
        markdown="# Other heading\n\nUnrelated body.",
        generated_at=datetime(2026, 6, 20, tzinfo=timezone.utc),
        tags=(("relevance", "survey"),),
    )

    headers = harness.auth_headers(user_id)
    keyword = await harness.core.get("/v1/reports?keyword=Distinct keyword", headers=headers)
    assert keyword.status_code == 200, keyword.text
    assert [item["id"] for item in keyword.json()["items"]] == [title_only]

    collected: list[str] = []
    cursor = None
    for _ in range(4):
        suffix = f"&cursor={cursor}" if cursor else ""
        page = await harness.core.get(
            "/v1/reports?page_size=2&relevance_tag=retrieval&category=ml"
            f"&contribution_type=method&min_rating=8{suffix}",
            headers=headers,
        )
        assert page.status_code == 200, page.text
        body = page.json()
        collected.extend(item["id"] for item in body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            break

    assert len(collected) == len(set(collected))
    assert set(collected) == matching


@pytest.mark.asyncio
async def test_rating_json_body_feeds_min_rating_filter(harness):
    """Rating kanonik body JSON tersimpan dan langsung memengaruhi filter rating."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    report_id = await _seed_report(
        harness, tenant_id, user_id,
        title="Rated through API",
        markdown="# Rated through API",
        generated_at=datetime(2026, 7, 1, tzinfo=timezone.utc),
        tags=(("relevance", "retrieval"),),
    )

    headers = harness.auth_headers(user_id)
    for score in (0, 11):
        invalid = await harness.core.put(
            f"/v1/reports/{report_id}/rating", json={"score": score}, headers=headers
        )
        assert invalid.status_code == 422

    saved = await harness.core.put(
        f"/v1/reports/{report_id}/rating", json={"score": 9}, headers=headers
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["score"] == 9

    listed = await harness.core.get("/v1/reports?min_rating=9", headers=headers)
    assert [item["id"] for item in listed.json()["items"]] == [report_id]

    excluded = await harness.core.get("/v1/reports?min_rating=10", headers=headers)
    assert excluded.json()["items"] == []


@pytest.mark.asyncio
async def test_library_facets_and_combined_format_category_filter(harness):
    """Facet memuat delapan kategori kanonik dan format tersimpan dengan filter gabungan."""
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    target = await _seed_report(
        harness, tenant_id, user_id, title="Matrix report", markdown="# Matrix",
        generated_at=datetime(2026, 8, 1, tzinfo=timezone.utc), tags=(("category", "ml"),),
    )
    wrong_format = await _seed_report(
        harness, tenant_id, user_id, title="Readthrough report", markdown="# Readthrough",
        generated_at=datetime(2026, 8, 2, tzinfo=timezone.utc), tags=(("category", "ml"),),
    )
    wrong_category = await _seed_report(
        harness, tenant_id, user_id, title="Matrix systems", markdown="# Systems",
        generated_at=datetime(2026, 8, 3, tzinfo=timezone.utc), tags=(("category", "systems"),),
    )
    async with harness.pool.acquire() as conn:
        await conn.execute(
            "UPDATE reports SET pipeline_version='aspect_matrix_v1' WHERE id=$1", target
        )
        await conn.execute(
            "UPDATE report_pipeline_artifacts SET pipeline_version='aspect_matrix_v1' WHERE report_id=$1",
            target,
        )
        await conn.execute(
            "UPDATE reports SET pipeline_version='prose_summary_v1' WHERE id=$1", wrong_category
        )
        await conn.execute(
            "UPDATE report_pipeline_artifacts SET pipeline_version='prose_summary_v1' WHERE report_id=$1",
            wrong_category,
        )

    headers = harness.auth_headers(user_id)
    facets = await harness.core.get("/v1/reports/facets", headers=headers)
    filtered = await harness.core.get(
        "/v1/reports?category=ml&pipeline_version=aspect_matrix_v1", headers=headers
    )
    unfiltered_page = await harness.core.get("/v1/reports?page_size=1", headers=headers)

    assert facets.status_code == 200, facets.text
    assert facets.json()["categories"] == [group.name for group in ARXIV_TAXONOMY]
    assert {item["pipeline_version"] for item in facets.json()["formats"]} == {
        "html_single_paper_v2", "aspect_matrix_v1", "prose_summary_v1"
    }
    assert filtered.status_code == 200, filtered.text
    assert [item["id"] for item in filtered.json()["items"]] == [target]
    assert filtered.json()["items"][0]["id"] != wrong_format
    assert unfiltered_page.json()["next_cursor"] is not None
