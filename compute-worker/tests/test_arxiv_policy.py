"""Deterministic S5A-T02 tests; no live Arxiv network is used."""

from datetime import datetime, timezone

import pytest

from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.arxiv_policy import (
    ALLOWED_CATEGORIES,
    ArxivPolicyError,
    ArxivSearchPlan,
    InvalidCategoryError,
    InvalidLimitError,
    UnsupportedQueryError,
    build_search_plan,
    execute_search,
)


FIXED_NOW = datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc)


class CountingAdapter:
    """Fake provider that proves the policy boundary is reached first."""

    def __init__(self, count: int = 10):
        self.calls = 0
        self.count = count

    async def search_arxiv(self, request):
        self.calls += 1
        candidates = [
            RawCandidate(
                arxiv_id=f"2608.{index:05d}",
                revision="v1",
                title=f"Candidate {index}",
                abstract="Synthetic test abstract",
                published_at=FIXED_NOW,
                source_url=f"https://arxiv.org/abs/2608.{index:05d}",
                search_rank=index,
            )
            for index in range(1, self.count + 1)
        ]
        return SearchOutput(
            candidates=candidates[: request.limit],
            query_hash=request.query_hash,
            fetched_at=FIXED_NOW,
        )


def test_policy_is_versioned_and_query_is_deterministic():
    first = build_search_plan(
        category_key="machine-learning",
        keyword_variant="broad",
        keywords=["transformers", "language models", "transformers"],
        now=FIXED_NOW,
    )
    second = build_search_plan(
        category_key="machine-learning",
        keyword_variant="broad",
        keywords=[" transformers ", "language   models"],
        now=FIXED_NOW,
    )

    assert first.policy_version == "s5a-t02-v1"
    assert first.arxiv_category == "cs.LG"
    assert first.query == second.query
    assert first.query_hash == second.query_hash
    assert first.sort_by == "submittedDate"
    assert first.sort_order == "descending"
    assert first.limit == 10
    assert "query=" in first.owner_summary()


@pytest.mark.asyncio
async def test_invalid_category_fails_before_provider_call():
    adapter = CountingAdapter()

    with pytest.raises(InvalidCategoryError):
        build_search_plan(
            category_key="quantum-fiction",
            keyword_variant="broad",
            keywords=["transformers"],
            now=FIXED_NOW,
        )

    assert adapter.calls == 0


@pytest.mark.asyncio
async def test_direct_invalid_plan_is_rejected_before_provider_call():
    """A forged public plan must not bypass the execution policy boundary."""

    adapter = CountingAdapter()
    invalid_plan = ArxivSearchPlan(
        policy_version="s5a-t02-v1",
        category_key="not-allowed",
        category_name="Forged Category",
        arxiv_category="evil.category",
        keyword_variant="broad",
        keywords=("agents",),
        page=1,
        limit=999,
        date_from=datetime(2026, 8, 14, 12, 0, tzinfo=timezone.utc),
        date_to=FIXED_NOW,
        sort_by="submittedDate",
        sort_order="descending",
        query="cat:evil.category",
        query_hash="forged",
    )

    with pytest.raises(ArxivPolicyError):
        await execute_search(adapter, invalid_plan)

    assert adapter.calls == 0


@pytest.mark.parametrize("limit", [0, 11, -1, True])
def test_limit_is_bounded(limit):
    with pytest.raises(InvalidLimitError):
        build_search_plan(
            category_key="ai",
            keyword_variant="broad",
            keywords=["agents"],
            limit=limit,
            now=FIXED_NOW,
        )


@pytest.mark.parametrize("keywords", [[], [""], ["cat:cs.AI"], ["machine AND learning"]])
def test_unsupported_query_values_are_rejected(keywords):
    with pytest.raises(UnsupportedQueryError):
        build_search_plan(
            category_key="ai",
            keyword_variant="broad",
            keywords=keywords,
            now=FIXED_NOW,
        )


@pytest.mark.asyncio
async def test_policy_produces_exactly_ten_display_candidates():
    adapter = CountingAdapter(count=12)
    plan = build_search_plan(
        category_key="nlp",
        keyword_variant="narrow",
        keywords=["retrieval augmented generation"],
        now=FIXED_NOW,
    )

    output = await execute_search(adapter, plan)

    assert adapter.calls == 1
    assert len(output.candidates) == 10
    assert output.query_hash == plan.query_hash


def test_all_owner_categories_map_to_canonical_arxiv_values():
    assert {item.arxiv_category for item in ALLOWED_CATEGORIES.values()} == {
        "cs.AI",
        "cs.LG",
        "cs.CL",
        "cs.CV",
        "cs.IR",
        "stat.ML",
    }


def test_explicit_date_window_is_bounded_and_deterministic():
    plan = build_search_plan(
        category_key="ai",
        keyword_variant="broad",
        keywords=["agents"],
        date_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        date_to=datetime(2025, 1, 31, tzinfo=timezone.utc),
    )

    assert plan.date_from == datetime(2025, 1, 1, tzinfo=timezone.utc)
    assert plan.date_to == datetime(2025, 1, 31, tzinfo=timezone.utc)
    assert "submittedDate:[202501010000 TO 202501310000]" in plan.query
