"""Pengujian eksekusi Format Critical Review dengan provider palsu."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import pytest

from compute_worker.service.report_formats.critical_review import (
    CriticalReviewFormatGateError,
)
from compute_worker.service.report_formats.critical_review_service import (
    generate_critical_review,
)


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


PAPER_TEXT = "hasil Tabel 2 dan Tabel 4: 83.00 dan 79.33"
VERDICT = "[MY NOTE] Arah temuan konsisten. [MY NOTE] Bukti terbatas. [MY NOTE] Perlu replikasi."


def _claims_response(first_explanation: str = "NOT STATED") -> dict[str, Any]:
    return {
        "claims": [
            {"claim": "C1 unggul", "evidence": "Tabel 2: 83.00", "explanation": first_explanation},
            {"claim": "C2 dua tahap", "evidence": "Tabel 4: 79.33", "explanation": "Sebab analisis lebih banyak"},
        ]
    }


def _answers_response(first_r6: str = "N/A") -> dict[str, Any]:
    return {
        "answers": [
            {"claim_index": 1, "r1": "YES", "r2": "NO", "r3": "YES", "r4": "YES", "r5": "NO", "r6": first_r6, "reason": "R3: baseline sama; R4: ada ablasi"},
            {"claim_index": 2, "r1": "NO", "r2": "NOT STATED", "r3": "YES", "r4": "YES", "r5": "NO", "r6": "NO", "reason": "R2: NOT STATED; R3: baseline sama"},
        ]
    }


def _sections_response() -> dict[str, Any]:
    return {
        "author_limits": ["Tiga prinsip belum mencakup semua keterampilan"],
        "reader_notes": ["[MY NOTE] R2: NOT STATED; hanya satu run dilaporkan"],
        "open_questions": ["Apakah hasil bertahan pada keluarga model lain?"],
        "verdict": VERDICT,
    }


@pytest.mark.asyncio
async def test_generate_critical_review_runs_four_stages_and_passes_gate() -> None:
    provider = _FakeProvider(
        [
            _claims_response(),
            _answers_response(),
            _sections_response(),
            {"issues": ["NONE"], "fixed_output": "x"},
        ]
    )

    artifacts = await generate_critical_review(provider=provider, paper_text=PAPER_TEXT)

    assert provider.calls == [
        "format_review_claims",
        "format_review_answers",
        "format_review_sections",
        "format_verify",
    ]
    assert artifacts.pipeline_version == "critical_review_v1"
    assert artifacts.logical_calls == 4
    assert artifacts.gate["passed"] is True
    assert artifacts.gate["scores"] == ["Sedang (60%)", "Lemah (33%)"]


@pytest.mark.asyncio
async def test_generate_critical_review_rejects_r6_rule_violation() -> None:
    provider = _FakeProvider(
        [
            _claims_response(first_explanation="Sebab analisis lebih banyak"),
            _answers_response(first_r6="N/A"),
            _sections_response(),
            {"issues": ["NONE"], "fixed_output": "x"},
        ]
    )

    with pytest.raises(CriticalReviewFormatGateError):
        await generate_critical_review(provider=provider, paper_text=PAPER_TEXT)

    assert provider.calls == [
        "format_review_claims",
        "format_review_answers",
        "format_review_sections",
        "format_verify",
    ]
