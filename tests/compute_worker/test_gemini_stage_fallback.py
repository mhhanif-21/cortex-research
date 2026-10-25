"""Deterministic tests for the v2 Gemini fallback boundary."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping

import pytest

from contracts.report_pipeline_v2 import ContentPlanOutput
from compute_worker.service.gemini_stage_fallback import (
    DEFAULT_STAGE_TIMEOUT_SECONDS,
    GEMINI_MODEL_FALLBACK_SEQUENCE,
    PLAN_TIMEOUT_SECONDS,
    WRITE_REPAIR_TIMEOUT_SECONDS,
    GeminiApprovalError,
    GeminiCredentialError,
    GeminiInputTooLargeError,
    GeminiProviderBudgetExceededError,
    GeminiProviderExhaustedError,
    GeminiProviderFatalError,
    GeminiStageFallbackClient,
    GeminiStageResponse,
    ProviderRequestBudget,
)


def _content_plan_body() -> str:
    return json.dumps(
        {
            "schema_id": "research-content-plan",
            "schema_version": "2.0",
            "key_findings": [
                {
                    "finding_id": "finding-1",
                    "source_section_ids": ["S2"],
                    "evidence_refs": ["evidence-1"],
                    "summary": "Source-grounded method finding.",
                }
            ],
        }
    )


def _accept_payload(payload: Mapping[str, object]) -> Mapping[str, object]:
    """Validator passthrough untuk menguji pemetaan timeout tanpa mengikat skema stage."""
    return payload


class SequenceTransport:
    def __init__(self, outcomes: list[GeminiStageResponse | BaseException]) -> None:
        self._outcomes = iter(outcomes)
        self.calls: list[tuple[str, Mapping[str, object], float]] = []

    async def __call__(
        self,
        model: str,
        payload: Mapping[str, object],
        timeout_seconds: float,
    ) -> GeminiStageResponse:
        self.calls.append((model, payload, timeout_seconds))
        outcome = next(self._outcomes)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _client(
    transport: SequenceTransport,
    *,
    budget: ProviderRequestBudget | None = None,
    api_key: str = "test-key",
    live_approved: bool = True,
    max_input_characters: int = 240_000,
) -> GeminiStageFallbackClient:
    return GeminiStageFallbackClient(
        transport=transport,
        api_key=api_key,
        live_approved=live_approved,
        budget=budget,
        max_input_characters=max_input_characters,
    )


@pytest.mark.asyncio
async def test_only_eligible_failures_advance_through_the_locked_model_sequence() -> None:
    transport = SequenceTransport(
        [
            GeminiStageResponse(status_code=429),
            GeminiStageResponse(status_code=503),
            GeminiStageResponse(status_code=200, body="not-json"),
            GeminiStageResponse(status_code=200, body=_content_plan_body()),
        ]
    )
    client = _client(transport)

    result = await client.invoke(
        stage="1a_content_plan",
        request_payload={"source": "safe-normalized-reference"},
        validator=ContentPlanOutput.model_validate,
    )

    assert result.effective_model == GEMINI_MODEL_FALLBACK_SEQUENCE[-1]
    assert [attempt.failure_kind for attempt in result.attempts[:-1]] == [
        "http_429",
        "http_5xx",
        "invalid_json",
    ]
    assert result.attempts[-1].status == "succeeded"
    assert client.budget.used == 4
    assert [call[0] for call in transport.calls] == list(GEMINI_MODEL_FALLBACK_SEQUENCE)
    assert {call[2] for call in transport.calls} == {PLAN_TIMEOUT_SECONDS}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stage", "expected_timeout"),
    [
        ("1b_structure_plan", PLAN_TIMEOUT_SECONDS),
        ("3_write", WRITE_REPAIR_TIMEOUT_SECONDS),
        ("4b_repair", WRITE_REPAIR_TIMEOUT_SECONDS),
        ("4_evaluate", DEFAULT_STAGE_TIMEOUT_SECONDS),
        ("5_signal", DEFAULT_STAGE_TIMEOUT_SECONDS),
    ],
)
async def test_stage_timeout_mapping_is_explicit(stage: str, expected_timeout: float) -> None:
    transport = SequenceTransport([GeminiStageResponse(status_code=200, body=_content_plan_body())])
    client = _client(transport)

    result = await client.invoke(
        stage=stage,  # type: ignore[arg-type]
        request_payload={"source": "safe"},
        validator=_accept_payload,
    )

    assert result.timeout_seconds == expected_timeout
    assert transport.calls[0][2] == expected_timeout


@pytest.mark.asyncio
async def test_schema_invalid_timeout_and_truncation_are_fallback_eligible() -> None:
    transport = SequenceTransport(
        [
            asyncio.TimeoutError(),
            GeminiStageResponse(status_code=200, body="{}"),
            GeminiStageResponse(status_code=200, body="{}", finish_reason="MAX_TOKENS"),
            GeminiStageResponse(status_code=200, body=_content_plan_body()),
        ]
    )

    result = await _client(transport).invoke(
        stage="1a_content_plan",
        request_payload={"source": "safe"},
        validator=ContentPlanOutput.model_validate,
    )

    assert [attempt.failure_kind for attempt in result.attempts[:-1]] == [
        "timeout",
        "schema_invalid",
        "truncated_output",
    ]


@pytest.mark.asyncio
async def test_404_is_fatal_and_does_not_try_the_next_model() -> None:
    transport = SequenceTransport([GeminiStageResponse(status_code=404, body="not found")])

    with pytest.raises(GeminiProviderFatalError) as error:
        await _client(transport).invoke(
            stage="3_write",
            request_payload={"source": "safe"},
            validator=ContentPlanOutput.model_validate,
        )

    assert error.value.failure_kind == "model_unavailable"
    assert len(transport.calls) == 1
    assert error.value.attempts[0].status == "fatal_failure"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("api_key", "live_approved", "max_input_characters", "payload", "error_type"),
    [
        ("", True, 100, {"source": "safe"}, GeminiCredentialError),
        ("test-key", False, 100, {"source": "safe"}, GeminiApprovalError),
        ("test-key", True, 10, {"source": "this payload is intentionally too large"}, GeminiInputTooLargeError),
    ],
)
async def test_preflight_failures_do_not_call_any_model(
    api_key: str,
    live_approved: bool,
    max_input_characters: int,
    payload: Mapping[str, object],
    error_type: type[Exception],
) -> None:
    transport = SequenceTransport([])

    with pytest.raises(error_type):
        await _client(
            transport,
            api_key=api_key,
            live_approved=live_approved,
            max_input_characters=max_input_characters,
        ).invoke(
            stage="1a_content_plan",
            request_payload=payload,
            validator=ContentPlanOutput.model_validate,
        )

    assert transport.calls == []


@pytest.mark.asyncio
async def test_hard_budget_includes_fallback_calls_and_stops_before_a_third_request() -> None:
    transport = SequenceTransport([asyncio.TimeoutError(), asyncio.TimeoutError()])
    client = _client(transport, budget=ProviderRequestBudget(cap=2))

    with pytest.raises(GeminiProviderBudgetExceededError) as error:
        await client.invoke(
            stage="1a_content_plan",
            request_payload={"source": "safe"},
            validator=ContentPlanOutput.model_validate,
        )

    assert client.budget.used == 2
    assert len(transport.calls) == 2
    assert [attempt.request_number for attempt in error.value.attempts] == [1, 2]


@pytest.mark.asyncio
async def test_all_fallback_models_exhaust_to_a_safe_terminal_error() -> None:
    transport = SequenceTransport(
        [GeminiStageResponse(status_code=408) for _ in GEMINI_MODEL_FALLBACK_SEQUENCE]
    )

    with pytest.raises(GeminiProviderExhaustedError) as error:
        await _client(transport).invoke(
            stage="1a_content_plan",
            request_payload={"source": "safe"},
            validator=ContentPlanOutput.model_validate,
        )

    assert len(error.value.attempts) == len(GEMINI_MODEL_FALLBACK_SEQUENCE)
    assert all(attempt.failure_kind == "http_408" for attempt in error.value.attempts)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 401, 403])
async def test_fatal_http_status_never_advances_fallback(status):
    """Input/auth fatal berhenti setelah satu panggilan tanpa menghabiskan urutan model."""
    transport = SequenceTransport([GeminiStageResponse(status_code=status)])
    client = _client(transport)
    with pytest.raises(GeminiProviderFatalError) as error:
        await client.invoke(stage="3_write", request_payload={"source": "safe"}, validator=_accept_payload)
    assert len(transport.calls) == client.budget.used == len(error.value.attempts) == 1


@pytest.mark.asyncio
async def test_cancelled_call_keeps_attempts_without_trying_another_model():
    """Cancellation mempertahankan lineage panggilan aktual dan tidak dianggap fallback."""
    from compute_worker.service.gemini_stage_fallback import GeminiStageCancelledError

    transport = SequenceTransport([GeminiStageResponse(status_code=429), asyncio.CancelledError()])
    client = _client(transport)
    with pytest.raises(GeminiStageCancelledError) as error:
        await client.invoke(stage="3_write", request_payload={"source": "safe"}, validator=_accept_payload)
    assert len(transport.calls) == client.budget.used == 2
    assert [item.failure_kind for item in error.value.attempts] == ["http_429", "cancelled"]
    assert error.value.attempts[-1].status == "fatal_failure"
