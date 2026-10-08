"""Pengujian eksekusi Format Number Facts dengan provider palsu."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import pytest

from compute_worker.service.report_formats.number_facts import (
    SECTION_HEADINGS,
    NumberFactsFormatGateError,
)
from compute_worker.service.report_formats.number_facts_service import generate_number_facts


@dataclass(frozen=True)
class _FakeInvocation:
    payload: Any
    effective_model: str = "fake-model"


class _FakeProvider:
    def __init__(self, responses: list[Mapping[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[str] = []

    async def invoke(self, *, stage: str, request_payload: Mapping[str, Any], validator: Any) -> _FakeInvocation:
        self.calls.append(stage)
        return _FakeInvocation(payload=validator(self._responses.pop(0)))


PAPER_TEXT = "hasil 83.00 pada Table 1."


def _rows_response() -> dict[str, Any]:
    return {
        "rows": [
            {"context": "main-results", "item": "akurasi", "value": "83.00", "where": "Table 1"}
        ]
    }


def _sections_response() -> dict[str, Any]:
    return {
        "sections": [
            {"heading": heading, "headers": ["Item", "Nilai"], "rows": [["akurasi", "83.00"]]}
            for heading in SECTION_HEADINGS
        ]
    }


@pytest.mark.asyncio
async def test_generate_number_facts_runs_three_stages_and_passes_gate() -> None:
    provider = _FakeProvider(
        [_rows_response(), _sections_response(), {"rules": ["METRICS 83.00"]}]
    )

    artifacts = await generate_number_facts(provider=provider, paper_text=PAPER_TEXT)

    assert provider.calls == [
        "format_number_rows",
        "format_number_sections",
        "format_number_rules",
    ]
    assert artifacts.pipeline_version == "number_facts_v1"
    assert artifacts.logical_calls == 3
    assert artifacts.gate["passed"] is True
    assert artifacts.gate["row_count"] == 1


@pytest.mark.asyncio
async def test_generate_number_facts_rejects_unsupported_number() -> None:
    sections = _sections_response()
    sections["sections"][0]["rows"] = [["akurasi", "99.99"]]
    provider = _FakeProvider([_rows_response(), sections, {"rules": ["METRICS 83.00"]}])

    with pytest.raises(NumberFactsFormatGateError):
        await generate_number_facts(provider=provider, paper_text=PAPER_TEXT)

    assert provider.calls == [
        "format_number_rows",
        "format_number_sections",
        "format_number_rules",
    ]
