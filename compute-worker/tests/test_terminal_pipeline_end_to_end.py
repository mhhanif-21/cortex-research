"""single-command owner-flow regressions."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from types import SimpleNamespace

import pytest

from compute_worker.domain.arxiv import RawCandidate, SearchOutput, SourceArtifact
from compute_worker.domain.arxiv_policy import build_search_plan
from compute_worker.domain.translation import TranslationBatchResult, translation_item_from_candidate

import terminal_pipeline_e2e as pipeline


def _args(**overrides):
    values = {
        "category": "machine-learning",
        "keywords": ["transformers"],
        "variant": "broad",
        "date_from": "2025-01-01T00:00:00Z",
        "date_to": "2025-01-31T23:59:00Z",
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def _candidate(index: int) -> RawCandidate:
    return RawCandidate(
        arxiv_id=f"2502.0{index:04d}",
        revision="v1",
        title=f"Paper {index}",
        abstract=f"English abstract {index}",
        published_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        source_url=f"https://arxiv.org/abs/2502.0{index:04d}",
        search_rank=index,
    )


def _batch():
    candidates = [_candidate(index) for index in range(1, 11)]
    items = [translation_item_from_candidate(candidate).model_copy(update={"abstract_id": f"Indonesian {index}", "status": "azure_translate"}) for index, candidate in enumerate(candidates, 1)]
    return candidates, items


def test_t11_live_owner_gate_requires_docker_and_all_provider_opt_ins(monkeypatch):
    monkeypatch.delenv("TERMINAL_EXECUTION_BOUNDARY", raising=False)
    with pytest.raises(RuntimeError, match="docker_execution_boundary_required"):
        pipeline._require_owner_gate()

    monkeypatch.setenv("TERMINAL_EXECUTION_BOUNDARY", "docker")
    monkeypatch.setenv("TERMINAL_LIVE_ARXIV_APPROVED", "yes")
    monkeypatch.setenv("TERMINAL_LIVE_TRANSLATOR_APPROVED", "yes")
    monkeypatch.delenv("TERMINAL_LIVE_GEMINI_APPROVED", raising=False)
    with pytest.raises(RuntimeError, match="TERMINAL_LIVE_GEMINI_APPROVED"):
        pipeline._require_owner_gate()


def test_t11_owner_args_clear_interactive_inputs(monkeypatch):
    answers = iter(["machine-learning", "transformers, diffusion", "", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    resolved = pipeline._owner_args(_args(category=None, keywords=None, date_from=None, date_to=None))

    assert resolved.category == "machine-learning"
    assert resolved.keywords == ["transformers", "diffusion"]
    assert resolved.date_from is None
    assert resolved.date_to is None


@pytest.mark.asyncio
async def test_t11_selection_requires_exactly_ten_translations_and_returns_provenance(monkeypatch):
    candidates, items = _batch()
    plan = build_search_plan(
        category_key="machine-learning",
        keyword_variant="broad",
        keywords=["transformers"],
        limit=10,
    )
    output = SearchOutput(
        candidates=candidates,
        query_hash=plan.query_hash,
        fetched_at=datetime.now(timezone.utc),
    )
    translation = TranslationBatchResult(
        items=items,
        translator_version="azure-translator-v1",
        request_count=1,
        retry_count=0,
        total_character_count=100,
    )

    class FakeTranslator:
        async def translate_batch(self, batch):
            return translation

    monkeypatch.setattr(pipeline.t05, "adapter_from_environment", lambda: FakeTranslator())
    monkeypatch.setattr(pipeline.t05, "_build_plan", lambda args, category: plan)
    monkeypatch.setattr(pipeline.t05, "_retrieve_and_translate", lambda plan, translator: _async_pair(output, translation))
    commands = iter(["11", "3"])
    monkeypatch.setattr("builtins.input", lambda _: next(commands))

    selected = await pipeline._select_paper(_args())

    assert selected is not None
    assert selected.item.arxiv_id == candidates[2].arxiv_id
    assert selected.session.translation.translated_count == 10


async def _async_pair(output, translation):
    return output, translation


@pytest.mark.asyncio
async def test_t11_source_stage_passes_selected_identity_and_private_provenance(monkeypatch, capsys):
    captured = {}

    class FakeAdapter:
        async def fetch_arxiv(self, request):
            captured["request"] = request
            return SourceArtifact(
                source_id="arxiv:2502.07071v3",
                arxiv_id="2502.07071",
                revision="v3",
                pdf_ref="private://sources/2502.07071/v3/pdf.bin",
                source_hash="sha256:" + "1" * 64,
                metadata_ref="private://sources/2502.07071/v3/metadata.xml",
                fetched_at=datetime.now(timezone.utc),
                text_ref="private://sources/2502.07071/v3/text.txt",
                text_hash="sha256:" + "2" * 64,
                extraction_status="ready",
                extractor_version="pypdf-v1",
                provenance_ref="private://sources/2502.07071/v3/provenance/hash.json",
                report_ready=True,
            )

    monkeypatch.setattr(pipeline, "ArxivLiveAdapter", FakeAdapter)
    selected = SimpleNamespace(item=SimpleNamespace(arxiv_id="2502.07071", revision="v3"))

    artifact = await pipeline._acquire_source(selected)

    assert captured["request"].arxiv_id == "2502.07071"
    assert captured["request"].revision == "v3"
    assert artifact.provenance_ref.startswith("private://")
    assert "api_key" not in capsys.readouterr().out.lower()


@pytest.mark.asyncio
async def test_t11_missing_checkpoint_does_not_start_controls(capsys):
    await pipeline._control_loop(None)

    output = capsys.readouterr().out
    assert "controls=unavailable" in output
    assert "provider" not in output.lower()


@pytest.mark.asyncio
async def test_t11_missing_live_gate_fails_before_owner_prompt(monkeypatch, capsys):
    monkeypatch.delenv("TERMINAL_EXECUTION_BOUNDARY", raising=False)
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("owner prompt must not run"))

    status = await pipeline.run_e2e(_args())

    assert status == 2
    assert "S5A-E2E status=BLOCKED" in capsys.readouterr().out
