"""Deterministic S5A-T05 parser and provenance-state tests."""

from datetime import datetime, timezone
from hashlib import sha256

import pytest

from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.arxiv_policy import build_search_plan
from compute_worker.domain.terminal_selection import TerminalSelectionSession, parse_selection_command
from compute_worker.domain.translation import TranslationBatchItem, TranslationBatchResult


def _candidate(index: int) -> RawCandidate:
    return RawCandidate(
        arxiv_id=f"2608.010{index:02d}",
        revision="v1",
        title=f"Paper {index}",
        abstract=f"English abstract {index}.",
        published_at=datetime(2026, 8, 16, 12, 0, tzinfo=timezone.utc),
        source_url=f"https://arxiv.org/abs/2608.010{index:02d}v1",
        search_rank=index,
        authors=[f"Author {index}"],
        categories=["cs.LG"],
        pdf_url=f"https://arxiv.org/pdf/2608.010{index:02d}v1",
    )


def _session() -> TerminalSelectionSession:
    candidates = [_candidate(index) for index in range(1, 11)]
    items = [
        TranslationBatchItem(
            arxiv_id=candidate.arxiv_id,
            revision=candidate.revision,
            title=candidate.title,
            abstract_en=candidate.abstract,
            abstract_id=f"Terjemahan {index}",
            source_url=candidate.source_url,
            source_hash=sha256(candidate.abstract.encode("utf-8")).hexdigest(),
            status="azure_translate",
            character_count=len(candidate.abstract),
        )
        for index, candidate in enumerate(candidates, start=1)
    ]
    plan = build_search_plan(
        category_key="machine-learning",
        keyword_variant="broad",
        keywords=["transformers"],
        date_from=datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc),
        date_to=datetime(2026, 8, 16, 12, 0, tzinfo=timezone.utc),
    )
    return TerminalSelectionSession(
        plan,
        SearchOutput(candidates=candidates, query_hash=plan.query_hash, fetched_at=plan.date_to),
        TranslationBatchResult(
            items=items,
            translator_version="test",
            request_count=1,
            retry_count=0,
            total_character_count=sum(item.character_count for item in items),
        ),
    )


@pytest.mark.parametrize(
    ("raw", "kind", "value"),
    [("1", "select", 1), ("refresh", "refresh", None), ("change-category", "change-category", None),
     ("change-category nlp", "change-category", "nlp"), ("retranslate", "retranslate", None), ("quit", "quit", None)],
)
def test_parse_supported_commands(raw, kind, value):
    command = parse_selection_command(raw)

    assert command.kind == kind
    assert command.value == value


def test_invalid_command_is_safe_and_selection_preserves_provenance():
    assert parse_selection_command("11").kind == "invalid"
    assert parse_selection_command("drop database").kind == "invalid"

    session = _session()
    selected = session.select(3)

    assert selected.arxiv_id == session.output.candidates[2].arxiv_id
    assert session.selected_index == 3


def test_replace_batch_clears_old_selection_and_rejects_mismatched_translation():
    session = _session()
    session.select(2)
    replacement = _session()
    replacement.plan = build_search_plan(
        category_key="nlp",
        keyword_variant="broad",
        keywords=["transformers"],
        date_from=datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc),
        date_to=datetime(2026, 8, 16, 12, 0, tzinfo=timezone.utc),
    )
    replacement_output = replacement.output.model_copy(update={"query_hash": replacement.plan.query_hash})
    session.replace_batch(replacement.plan, replacement_output, replacement.translation)

    assert session.selected_index is None
    assert session.batch_number == 2
    assert session.plan.category_key == "nlp"

    mismatched = _session().translation.model_copy(update={"items": list(reversed(_session().translation.items))})
    with pytest.raises(ValueError, match="provenance"):
        session.replace_translation(mismatched)


def test_session_rejects_query_hash_mismatch_before_accepting_batch():
    session = _session()
    invalid_output = session.output.model_copy(update={"query_hash": "wrong-query-hash"})

    with pytest.raises(ValueError, match="query_hash"):
        TerminalSelectionSession(session.plan, invalid_output, session.translation)

    with pytest.raises(ValueError, match="query_hash"):
        session.replace_batch(session.plan, invalid_output, session.translation)


def test_session_rejects_source_hash_mismatch_for_batch_and_retranslate():
    session = _session()
    invalid_items = list(session.translation.items)
    invalid_items[0] = invalid_items[0].model_copy(update={"source_hash": "wrong-source-hash"})
    invalid_translation = session.translation.model_copy(update={"items": invalid_items})

    with pytest.raises(ValueError, match="source_hash"):
        TerminalSelectionSession(session.plan, session.output, invalid_translation)

    with pytest.raises(ValueError, match="source_hash"):
        session.replace_batch(session.plan, session.output, invalid_translation)

    with pytest.raises(ValueError, match="source_hash"):
        session.replace_translation(invalid_translation)
