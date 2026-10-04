"""Owner-command regressions for bounded translation provider failures."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.translation import (
    TranslationCredentialError,
    TranslationError,
    TranslationQuotaError,
    TranslationTimeoutError,
    TranslationUpstreamError,
)


REPOSITORY_ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT / "scripts" / "tools"))

import azure_translation_batch as owner_command  # noqa: E402


def _candidate(index: int) -> RawCandidate:
    return RawCandidate(
        arxiv_id=f"2608.000{index:02d}",
        revision="v1",
        title=f"Synthetic paper {index}",
        abstract=f"Canonical English abstract {index}.",
        published_at=datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc),
        source_url=f"https://arxiv.org/abs/2608.000{index:02d}v1",
        search_rank=index,
        authors=[f"Author {index}"],
        categories=["cs.LG"],
        pdf_url=f"https://arxiv.org/pdf/2608.000{index:02d}v1",
    )


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [
        (TranslationQuotaError(), "translation_unavailable"),
        (TranslationCredentialError(), "translation_unavailable"),
        (TranslationTimeoutError(), "translation_pending"),
        (TranslationUpstreamError(), "translation_pending"),
    ],
)
def test_owner_command_renders_all_ten_english_abstracts_after_provider_failure(
    monkeypatch, capsys, failure: TranslationError, expected_status: str
):
    candidates = [_candidate(index) for index in range(1, 11)]
    calls = 0

    async def fake_execute_search(adapter, plan):
        return SearchOutput(
            candidates=candidates,
            query_hash=plan.query_hash,
            fetched_at=datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc),
        )

    class FailingTranslator:
        async def translate_batch(self, items):
            nonlocal calls
            calls += 1
            raise failure

    monkeypatch.setenv("TERMINAL_LIVE_ARXIV_APPROVED", "yes")
    monkeypatch.setenv("TERMINAL_LIVE_TRANSLATOR_APPROVED", "yes")
    monkeypatch.setattr(owner_command, "execute_search", fake_execute_search)
    monkeypatch.setattr(owner_command, "adapter_from_environment", lambda: FailingTranslator())

    args = owner_command.argparse.Namespace(
        category="machine-learning",
        variant="broad",
        keywords=["transformers"],
        date_from="2026-08-14T12:00:00Z",
        date_to="2026-08-15T12:00:00Z",
        retranslate=False,
    )
    exit_code = asyncio.run(owner_command._run(args))
    rendered = capsys.readouterr().out

    assert exit_code == 1
    assert calls == 1
    assert "S5A-T04 status=DEGRADED" in rendered
    assert rendered.count("English fallback :") == 10
    assert rendered.count(f"Status      : {expected_status}") == 10
    assert "Canonical English abstract 1." in rendered
    assert "FAIL reason" not in rendered
