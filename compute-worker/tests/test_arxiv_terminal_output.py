"""Regression tests for readable S5A-T03 owner terminal output."""

from datetime import datetime, timezone

from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.arxiv_policy import build_search_plan
from compute_worker.domain.translation import TranslationBatchItem, TranslationBatchResult
from compute_worker.presentation.arxiv_terminal import render_policy, render_retrieval, render_translation


def test_policy_output_is_sectioned_and_wraps_query():
    plan = build_search_plan(
        category_key="machine-learning",
        keyword_variant="broad",
        keywords=["transformers"],
        now=datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc),
    )

    rendered = render_policy(plan)

    assert rendered.startswith("S5A-ARXIV RETRIEVAL\n")
    assert "Category    : machine-learning (cs.LG)" in rendered
    assert "Date window : 2026-08-14T12:00:00+00:00 -> 2026-08-15T12:00:00+00:00" in rendered
    assert "Query       :\n     cat:cs.LG" in rendered
    assert "Query hash  :" in rendered


def test_retrieval_output_uses_numbered_multiline_candidate_blocks():
    plan = build_search_plan(
        category_key="nlp",
        keyword_variant="narrow",
        keywords=["retrieval augmented generation"],
        now=datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc),
    )
    candidate = RawCandidate(
        arxiv_id="2608.00001",
        revision="v1",
        title="A long paper title that remains readable in a terminal",
        abstract="abstract",
        published_at=datetime(2026, 8, 15, 11, 0, tzinfo=timezone.utc),
        source_url="https://arxiv.org/abs/2608.00001v1",
        search_rank=1,
        authors=["Author One", "Author Two"],
        categories=["cs.CL", "cs.AI"],
        pdf_url="https://arxiv.org/pdf/2608.00001v1",
    )
    output = SearchOutput(candidates=[candidate], query_hash=plan.query_hash, fetched_at=plan.date_to)

    rendered = render_retrieval(plan, output)

    assert "S5A-ARXIV status=PARTIAL" in rendered
    assert "[01] A long paper title" in rendered
    assert "     ID          : 2608.00001v1" in rendered
    assert "     Authors     : Author One, Author Two" in rendered
    assert "     Categories  : cs.CL, cs.AI" in rendered
    assert "     Source      : https://arxiv.org/abs/2608.00001v1" in rendered


def test_translation_output_shows_indonesian_and_degraded_english_fallback():
    result = TranslationBatchResult(
        items=[
            TranslationBatchItem(
                arxiv_id="2608.00001",
                revision="v1",
                title="Translated paper",
                abstract_en="The original English abstract remains canonical.",
                abstract_id="Abstrak Bahasa Indonesia yang ditampilkan.",
                source_url="https://arxiv.org/abs/2608.00001v1",
                source_hash="hash-1",
                status="azure_translate",
                character_count=48,
            ),
            TranslationBatchItem(
                arxiv_id="2608.00002",
                revision="v1",
                title="Unavailable paper",
                abstract_en="English remains visible when translation is unavailable.",
                source_url="https://arxiv.org/abs/2608.00002v1",
                source_hash="hash-2",
                status="translation_unavailable",
                character_count=55,
                error_category="quota_or_cost_guard",
            ),
        ],
        translator_version="azure-translator-v1",
        request_count=1,
        retry_count=0,
        total_character_count=103,
    )

    rendered = render_translation(result)

    assert "Status       : PARTIAL" in rendered
    assert "Indonesian  :" in rendered
    assert "Abstrak Bahasa Indonesia yang ditampilkan." in rendered
    assert "English fallback :" in rendered
    assert "English remains visible" in rendered
    assert "raw_payload_printed=false secrets_printed=false" in rendered
