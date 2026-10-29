"""Pengujian HTTP untuk sort Library global, ties, filter dan batas cursor akun."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from tests.e2e import seed
from tests.e2e.test_report_pagination_filters_e2e import _seed_report


@pytest.mark.asyncio
@pytest.mark.parametrize("group_by_paper", [False, True])
@pytest.mark.parametrize("sort", ["newest", "oldest", "highest_rated"])
async def test_library_sort_spans_pages_and_binds_cursor_to_query_scope(harness, sort, group_by_paper):
    """Setiap mode mengikuti urutan global dan menolak cursor beda filter, mode, atau akun."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    other_tenant, other_user = seed.new_scope()
    await seed.seed_scope(harness.pool, other_tenant, other_user)
    base = datetime(2026, 10, 1, tzinfo=timezone.utc)
    expected = []
    for index, rating in enumerate([None, 9, 4, 9, 9, None, 10]):
        timestamp = base + timedelta(days=index // 2)
        report = await _seed_report(harness, tenant, user, title=f"Library {index}", markdown="# Title\n\nEvidence", generated_at=timestamp, rating=rating, tags=(("category", "cs.ai"),))
        expected.append((rating or 0, timestamp, report))
    await _seed_report(harness, other_tenant, other_user, title="Foreign", markdown="# Foreign", generated_at=base, rating=10, tags=(("category", "cs.ai"),))
    await _seed_report(harness, tenant, user, title="Filtered", markdown="# Filtered", generated_at=base, rating=10, tags=(("category", "physics"),))
    expected.sort(key=(lambda row: row if sort == "highest_rated" else row[1:]), reverse=sort != "oldest")
    params = {"group_by_paper": group_by_paper, "sort": sort, "page_size": 2, "category": "cs.ai"}
    cursor = None
    collected = []
    first_cursor = None
    for _ in range(5):
        page = await harness.core.get("/v1/reports", params={**params, **({"cursor": cursor} if cursor else {})}, headers=harness.auth_headers(user))
        assert page.status_code == 200, page.text
        body = page.json()
        collected.extend(item["id"] for item in body["items"])
        cursor = body["next_cursor"]
        first_cursor = first_cursor or cursor
        if cursor is None:
            break
    assert collected == [row[2] for row in expected]
    assert len(collected) == len(set(collected)) == 7
    for overrides, account in [({"sort": "oldest" if sort != "oldest" else "newest"}, user), ({"category": "physics"}, user), ({"group_by_paper": not group_by_paper}, user), ({}, other_user)]:
        response = await harness.core.get("/v1/reports", params={**params, "cursor": first_cursor, **overrides}, headers=harness.auth_headers(account))
        assert response.status_code == 422, response.text
    invalid = await harness.core.get("/v1/reports?sort=arbitrary", headers=harness.auth_headers(user))
    assert invalid.status_code == 422
