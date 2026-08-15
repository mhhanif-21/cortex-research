"""Deterministic S5-E03 evaluation for privacy-safe logs and notifications.

The evaluator uses synthetic sensitive markers and checks only metadata,
redacted lineage, and safe notification identity. It never sends a provider
request and never persists a raw prompt, response, secret, or hidden reasoning.

Traceability: S5-E03, SA-004, AID-011, AID-016, IC-LLM-001, IC-NOTIF-001,
ERR-001..009, and TDS-012.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

from compute_worker.domain.llm_lineage import InMemoryLlmCallLogRepository
from compute_worker.domain.llm_port import LlmCallContext, LlmRequest
from compute_worker.domain.report_notification import (
    ReportNotificationDetails,
    ReportNotificationFactory,
)
from compute_worker.service.llm_call_logging import LlmCallLogger, REDACTED_VALUE, redact_metadata


MANIFEST_PATH = (
    Path(__file__).parents[1]
    / "fixtures"
    / "s5"
    / "e03-redaction-no-cot"
    / "manifest.json"
)


def _load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _request() -> LlmRequest:
    context = LlmCallContext(
        run_id=uuid4(),
        job_id=uuid4(),
        node_id="3_write",
        call_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        attempt=1,
        prompt_version="synthetic-v1",
        model_version="fake-model",
        schema_version="1.0",
        input_hash="",
        prompt_id="synthetic.report",
    )
    return LlmRequest(
        system_instruction="Synthetic trusted instruction.",
        user_content="Synthetic paper content.",
        schema_id="report-draft-output",
        schema_version="1.0",
        context=context,
    )


@pytest.mark.parametrize(
    "case",
    _load_manifest()["cases"],
    ids=lambda case: case["id"],
)
def test_s5_e03_fixture_manifest_is_executable(case: dict) -> None:
    """Every E03 fixture declares a supported redaction boundary."""
    assert case["kind"] in {
        "lineage",
        "provider_error",
        "notification",
        "audit",
        "notification_delivery",
    }
    assert case["expected"]


def test_s5_e03_lineage_keeps_hashes_but_rejects_sensitive_metadata() -> None:
    sensitive = {
        "api_key": "synthetic-api-key",
        "authorization": "Bearer synthetic-token",
        "raw_prompt": "synthetic raw prompt",
        "raw_response": "synthetic raw response",
        "chain_of_thought": "synthetic hidden reasoning",
        "reasoning": "synthetic reasoning trace",
        "safe_node": "3_write",
    }
    redacted = redact_metadata(sensitive)

    assert redacted["api_key"] == REDACTED_VALUE
    assert redacted["authorization"] == REDACTED_VALUE
    assert redacted["raw_prompt"] == REDACTED_VALUE
    assert redacted["raw_response"] == REDACTED_VALUE
    assert redacted["chain_of_thought"] == REDACTED_VALUE
    assert redacted["reasoning"] == REDACTED_VALUE
    assert redacted["safe_node"] == "3_write"

    repository = InMemoryLlmCallLogRepository()
    record = LlmCallLogger(repository).requested(
        _request(),
        provider="fake",
        metadata=sensitive,
    )
    serialized = repr(record)

    for value in sensitive.values():
        if value != "3_write":
            assert value not in serialized
    assert record.prompt_hash.startswith("sha256:")
    assert record.input_hash.startswith("sha256:")
    assert record.raw_payload_ref is None


def test_s5_e03_report_notification_contains_identity_but_no_model_payload() -> None:
    details = ReportNotificationDetails(
        tenant_id=uuid4(),
        user_id=uuid4(),
        job_id=uuid4(),
        arxiv_id="2401.12345",
        title="Synthetic Paper Title",
        correlation_id=uuid4(),
    )

    notification = ReportNotificationFactory.complete(details)
    notification_text = " ".join(
        value or ""
        for value in (notification.title, notification.body, notification.deep_link)
    ).lower()

    assert "synthetic paper title" in notification_text
    assert "2401.12345" in notification_text
    for forbidden in ("prompt", "response", "signal", "reasoning", "chain_of_thought", "api_key"):
        assert forbidden not in notification_text
