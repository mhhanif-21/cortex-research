"""Pengujian eksekusi generik Format Prose Summary dengan provider palsu."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import pytest

from compute_worker.service.report_formats.prose import PARAGRAPH_LABELS, ProseFormatGateError
from compute_worker.service.report_formats.prose_service import generate_prose

INDONESIAN_FILLER = ("adalah", "kata", "yang", "dan", "ini", "untuk")


@dataclass(frozen=True)
class _FakeInvocation:
    payload: Any
    effective_model: str = "fake-model"


class _FakeProvider:
    """Provider palsu yang menyimpan urutan stage dan respons tervalidasi."""

    def __init__(self, responses: list[Mapping[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[str] = []
        self.requests: list[Mapping[str, Any]] = []

    async def invoke(self, *, stage: str, request_payload: Mapping[str, Any], validator: Any) -> _FakeInvocation:
        self.calls.append(stage)
        self.requests.append(request_payload)
        return _FakeInvocation(payload=validator(self._responses.pop(0)))


def _text(words: int = 60, number: str | None = None) -> str:
    body = [INDONESIAN_FILLER[index % len(INDONESIAN_FILLER)] for index in range(words - (1 if number else 0))]
    if number:
        body.append(number)
    return " ".join(body)


def _outline_response() -> dict[str, Any]:
    return {
        "paragraphs": [
            {"heading": f"Heading {index}", "key_points": ["a", "b", "c"]}
            for index in range(1, 6)
        ]
    }


def _prose_response(number: str | None = None) -> dict[str, Any]:
    return {
        "paragraphs": [
            {"label": label, "text": _text(60, number)} for label in PARAGRAPH_LABELS
        ]
    }


PAPER_TEXT = "Hasil utama 83.00 pada Table 2."


@pytest.mark.asyncio
async def test_generate_prose_runs_three_stages_and_passes_gate() -> None:
    provider = _FakeProvider(
        [_outline_response(), _prose_response("83.00"), {"issues": ["NONE"], "fixed_output": "x"}]
    )

    artifacts = await generate_prose(provider=provider, paper_text=PAPER_TEXT)

    assert provider.calls == ["format_outline", "format_prose", "format_verify"]
    assert artifacts.pipeline_version == "prose_summary_v1"
    assert artifacts.logical_calls == 3
    assert artifacts.gate["passed"] is True
    assert artifacts.final_markdown.count("**") >= 10
    assert provider.requests[0]["untrusted_input"]["prompt_text"]
    assert provider.requests[0]["trusted_prompt"]["output_schema_id"] == "report-prose-outline@1.0"


@pytest.mark.asyncio
async def test_generate_prose_gate_failure_raises_without_extra_calls() -> None:
    english = {
        "paragraphs": [
            {"label": label, "text": "This paragraph is written entirely in English words."}
            for label in PARAGRAPH_LABELS
        ]
    }
    provider = _FakeProvider([_outline_response(), english, {"issues": ["NONE"], "fixed_output": "x"}])

    with pytest.raises(ProseFormatGateError):
        await generate_prose(provider=provider, paper_text=PAPER_TEXT)

    assert provider.calls == ["format_outline", "format_prose", "format_verify"]


@pytest.mark.asyncio
async def test_generate_prose_uses_fixed_output_when_issues_present() -> None:
    provider = _FakeProvider(
        [
            _outline_response(),
            _prose_response("99.99"),
            {"issues": ["angka 99.99 tidak ada"], "fixed_output": "**Masalah.** " + _text(60, "83.00") + "\n\n" + "\n\n".join(
                f"**{label}.** {_text(60, '83.00')}" for label in PARAGRAPH_LABELS[1:]
            )},
        ]
    )

    artifacts = await generate_prose(provider=provider, paper_text=PAPER_TEXT)

    assert artifacts.gate["passed"] is True
    assert artifacts.verification_issues == ("angka 99.99 tidak ada",)
