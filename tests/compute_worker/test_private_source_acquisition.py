"""Docker-mounted owner regressions for source readiness output."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

from compute_worker.domain.arxiv import ArxivMalformedDataError, SourceArtifact


REPOSITORY_ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT / "scripts" / "tools"))

import private_source_acquisition as owner_command  # noqa: E402


def _artifact() -> SourceArtifact:
    return SourceArtifact(
        source_id="arxiv:2608.00001v1",
        arxiv_id="2608.00001",
        revision="v1",
        pdf_ref="private://sources/2608.00001/v1/pdf/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.pdf",
        source_hash="sha256:" + "a" * 64,
        metadata_ref="private://sources/2608.00001/v1/metadata/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.json",
        fetched_at=datetime(2026, 8, 16, tzinfo=timezone.utc),
        text_ref="private://sources/2608.00001/v1/text/cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc.txt",
        text_hash="sha256:" + "c" * 64,
        extraction_status="ready",
        extractor_version="pdf-text.v1",
        provenance_ref="private://sources/2608.00001/v1/provenance/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.json",
        report_ready=True,
    )


def test_owner_command_renders_ready_source_without_raw_content(monkeypatch, capsys):
    class FakeAdapter:
        async def fetch_arxiv(self, request):
            assert request.arxiv_id == "2608.00001"
            assert request.revision == "v1"
            assert request.expected_content == "full_text"
            return _artifact()

    monkeypatch.setenv("TERMINAL_EXECUTION_BOUNDARY", "docker")
    monkeypatch.setenv("TERMINAL_LIVE_ARXIV_APPROVED", "yes")
    monkeypatch.setattr(owner_command, "ArxivLiveAdapter", lambda: FakeAdapter())

    exit_code = asyncio.run(
        owner_command._run(
            owner_command.argparse.Namespace(arxiv_id="2608.00001", revision="v1")
        )
    )
    rendered = capsys.readouterr().out

    assert exit_code == 0
    assert "S5A-T06 status=READY" in rendered
    assert "metadata: OK" in rendered
    assert "pdf: OK" in rendered
    assert "text: READY" in rendered
    assert "report_ready: true" in rendered
    assert "private://sources/2608.00001/v1/pdf/" in rendered
    assert "private://sources/2608.00001/v1/text/" in rendered
    assert "Paper text" not in rendered


def test_owner_command_blocks_unreadable_source(monkeypatch, capsys):
    class FailingAdapter:
        async def fetch_arxiv(self, request):
            raise ArxivMalformedDataError("private provider payload must not be shown")

    monkeypatch.setenv("TERMINAL_EXECUTION_BOUNDARY", "docker")
    monkeypatch.setenv("TERMINAL_LIVE_ARXIV_APPROVED", "yes")
    monkeypatch.setattr(owner_command, "ArxivLiveAdapter", lambda: FailingAdapter())

    exit_code = asyncio.run(
        owner_command._run(
            owner_command.argparse.Namespace(arxiv_id="2608.00001", revision="v1")
        )
    )
    rendered = capsys.readouterr().out

    assert exit_code == 2
    assert "S5A-T06 status=BLOCKED reason=ArxivMalformedDataError" in rendered
    assert "report_ready: false" in rendered
    assert "private provider payload" not in rendered


@pytest.mark.parametrize(
    "environment",
    [
        {"TERMINAL_EXECUTION_BOUNDARY": "host", "TERMINAL_LIVE_ARXIV_APPROVED": "yes"},
        {"TERMINAL_EXECUTION_BOUNDARY": "docker", "TERMINAL_LIVE_ARXIV_APPROVED": "no"},
    ],
)
def test_owner_command_requires_docker_and_explicit_live_opt_in(monkeypatch, capsys, environment):
    for key, value in environment.items():
        monkeypatch.setenv(key, value)

    exit_code = asyncio.run(
        owner_command._run(
            owner_command.argparse.Namespace(arxiv_id="2608.00001", revision="v1")
        )
    )
    rendered = capsys.readouterr().out

    assert exit_code == 2
    assert "report_ready: false" in rendered
