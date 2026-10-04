"""Docker-mounted owner-loop regression for explicit provider-call routing."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sys

from compute_worker.domain.arxiv import RawCandidate, SearchOutput
from compute_worker.domain.translation import TranslationBatchItem, TranslationBatchResult


REPOSITORY_ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT / "scripts" / "tools"))

import terminal_paper_selection as owner_command  # noqa: E402


def _candidate(index: int) -> RawCandidate:
    return RawCandidate(
        arxiv_id=f"2608.020{index:02d}",
        revision="v1",
        title=f"Synthetic paper {index}",
        abstract=f"Canonical English abstract {index}.",
        published_at=datetime(2026, 8, 16, 12, 0, tzinfo=timezone.utc),
        source_url=f"https://arxiv.org/abs/2608.020{index:02d}v1",
        search_rank=index,
        authors=[f"Author {index}"],
        categories=["cs.LG"],
        pdf_url=f"https://arxiv.org/pdf/2608.020{index:02d}v1",
    )


def test_owner_loop_routes_only_explicit_commands_to_provider(monkeypatch, capsys):
    candidates = [_candidate(index) for index in range(1, 11)]
    search_categories = []
    translation_calls = 0

    async def fake_execute_search(adapter, plan):
        search_categories.append(plan.category_key)
        return SearchOutput(candidates=candidates, query_hash=plan.query_hash, fetched_at=plan.date_to)

    class FakeTranslator:
        async def translate_batch(self, items):
            nonlocal translation_calls
            translation_calls += 1
            return TranslationBatchResult(
                items=[
                    item.model_copy(
                        update={
                            "abstract_id": f"Terjemahan {index}",
                            "status": "azure_translate",
                            "character_count": len(item.abstract_en),
                        }
                    )
                    for index, item in enumerate(items, start=1)
                ],
                translator_version="test",
                request_count=1,
                retry_count=0,
                total_character_count=sum(len(item.abstract_en) for item in items),
            )

    commands = iter(["1", "retranslate", "refresh", "change-category", "nlp", "quit"])
    prompts = []
    monkeypatch.setenv("TERMINAL_LIVE_ARXIV_APPROVED", "yes")
    monkeypatch.setenv("TERMINAL_LIVE_TRANSLATOR_APPROVED", "yes")
    monkeypatch.setattr(owner_command, "execute_search", fake_execute_search)
    monkeypatch.setattr(owner_command, "adapter_from_environment", lambda: FakeTranslator())
    monkeypatch.setattr("builtins.input", lambda prompt="": (prompts.append(prompt), next(commands))[1])

    args = owner_command.argparse.Namespace(
        category="machine-learning",
        keywords=["transformers"],
        variant="broad",
        date_from="2026-08-15T12:00:00Z",
        date_to="2026-08-16T12:00:00Z",
    )
    exit_code = asyncio.run(owner_command._run(args))
    rendered = capsys.readouterr().out

    assert exit_code == 0
    assert search_categories == ["machine-learning", "machine-learning", "nlp"]
    assert translation_calls == 4
    assert "S5A-T05 SELECTION" in rendered
    assert "S5A-T05 status=QUIT" in rendered
    assert "S5A-T05 input=INVALID" not in rendered
    assert owner_command.COMMAND_PROMPT in prompts
    assert "  1-10            pilih paper" in rendered
    assert any("Masukkan category key" in prompt for prompt in prompts)
