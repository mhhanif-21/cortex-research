"""Pengujian eksekusi Format Aspect Matrix dengan provider palsu."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import pytest

from compute_worker.service.report_formats.matrix import MATRIX_ASPECTS, MatrixFormatGateError
from compute_worker.service.report_formats.matrix_service import generate_matrix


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


PAPER_TEXT = "hasil 83.00 pada Table 2."


def _aspect_lines() -> dict[str, Any]:
    return {"lines": [f"{aspect} | Isi aspek 83.00" for aspect in MATRIX_ASPECTS]}


@pytest.mark.asyncio
async def test_generate_matrix_runs_three_stages_and_passes_gate() -> None:
    provider = _FakeProvider(
        [
            _aspect_lines(),
            {"note": "[MY NOTE] sampel kecil"},
            {"issues": ["NONE"], "fixed_output": "x"},
        ]
    )

    artifacts = await generate_matrix(provider=provider, paper_text=PAPER_TEXT)

    assert provider.calls == ["format_aspect_lines", "format_note", "format_verify"]
    assert artifacts.pipeline_version == "aspect_matrix_v1"
    assert artifacts.logical_calls == 3
    assert artifacts.gate["passed"] is True
    assert artifacts.gate["row_count"] == 19


@pytest.mark.asyncio
async def test_generate_matrix_gate_failure_raises_without_extra_calls() -> None:
    provider = _FakeProvider(
        [
            _aspect_lines(),
            {"note": "catatan tanpa penanda"},
            {"issues": ["NONE"], "fixed_output": "x"},
        ]
    )

    with pytest.raises(MatrixFormatGateError):
        await generate_matrix(provider=provider, paper_text=PAPER_TEXT)

    assert provider.calls == ["format_aspect_lines", "format_note", "format_verify"]
