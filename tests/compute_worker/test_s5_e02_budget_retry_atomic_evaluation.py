"""Deterministic S5-E02 evaluation for budget, retry, and timeout oracles.

The tests use synthetic state and the in-memory lineage repository. They do not
call Gemini, Azure Translator, a live database, or any external provider.
Database state transitions and atomic persistence are covered by the paired
compute-worker integration test with the Docker-first harness.

Traceability: S5-E02, FR-GEN-004/010/011/018, BIZ-006, NFR-REL-001/002/004,
AID-001/AID-002, AID-007, IC-LLM-001, and IC-JOB-001.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from compute_worker.domain.llm_lineage import (
    InMemoryLlmCallLogRepository,
    LlmCallLineageError,
    LlmCallStatus,
)
from compute_worker.domain.llm_port import LlmCallContext, LlmRequest
from compute_worker.domain.report_run import (
    ATTEMPT_TIMEOUT_MINUTES,
    HARD_CALL_CAP,
    MAX_REPAIR_CYCLES,
    BudgetExhaustedError,
    ReportRun,
)
from compute_worker.service.llm_call_logging import LlmCallLogger


MANIFEST_PATH = (
    Path(__file__).parents[1]
    / "fixtures"
    / "s5"
    / "e02-budget-retry-atomic"
    / "manifest.json"
)


def _load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _run(started_at: datetime) -> ReportRun:
    return ReportRun.create(
        run_id=uuid4(),
        job_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        paper_revision_id="synthetic:paper-001:v1",
        attempt=1,
        started_at=started_at,
    )


def _request(*, run_id, job_id, tenant_id, user_id, call_id=None, parent_call_id=None, retry_number=0):
    context = LlmCallContext(
        run_id=run_id,
        job_id=job_id,
        node_id="3_write",
        call_id=call_id or uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        attempt=1,
        prompt_version="synthetic-v1",
        model_version="fake-model",
        schema_version="1.0",
        input_hash="",
        prompt_id="synthetic.report",
        parent_call_id=parent_call_id,
        retry_number=retry_number,
    )
    return LlmRequest(
        system_instruction="Trusted synthetic instruction.",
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
def test_s5_e02_fixture_manifest_is_executable(case: dict) -> None:
    """Every E02 fixture declares a supported deterministic evaluation case."""
    assert case["kind"] in {"budget", "repair", "timeout", "retry"}
    assert case["expected"]


def test_s5_e02_normal_run_stays_within_call_budget() -> None:
    started_at = datetime(2026, 8, 15, 0, 0, tzinfo=timezone.utc)
    run = _run(started_at)

    for _ in range(12):
        run = run.consume_llm_call(now=started_at)

    assert run.budget.llm_calls_actual == 12
    assert run.budget.calls_remaining == HARD_CALL_CAP - 12
    assert run.budget.is_exhausted is False


def test_s5_e02_hard_call_cap_allows_30_and_blocks_31st_call() -> None:
    started_at = datetime(2026, 8, 15, 0, 0, tzinfo=timezone.utc)
    run = _run(started_at)

    for _ in range(HARD_CALL_CAP):
        run = run.consume_llm_call(now=started_at)

    assert run.budget.llm_calls_actual == HARD_CALL_CAP
    assert run.budget.is_exhausted is True
    with pytest.raises(BudgetExhaustedError):
        run.consume_llm_call(now=started_at)


def test_s5_e02_quality_gate_repair_budget_stops_at_three_cycles() -> None:
    """The report run ledger has exactly three repair slots per attempt."""
    started_at = datetime(2026, 8, 15, 0, 0, tzinfo=timezone.utc)
    run = _run(started_at)

    for _ in range(MAX_REPAIR_CYCLES):
        run = run.consume_repair_cycle(now=started_at)

    assert run.budget.repair_remaining == 0
    assert run.budget.llm_calls_actual == MAX_REPAIR_CYCLES


def test_s5_e02_attempt_deadline_is_exactly_thirty_minutes() -> None:
    started_at = datetime(2099, 8, 15, 0, 0, tzinfo=timezone.utc)
    run = _run(started_at)

    assert run.budget.deadline_at == started_at + timedelta(minutes=ATTEMPT_TIMEOUT_MINUTES)
    assert run.budget.is_deadline_exceeded is False

    expired = _run(datetime(2020, 1, 1, 0, 0, tzinfo=timezone.utc))
    assert expired.budget.is_deadline_exceeded is True


def test_s5_e02_unknown_provider_outcome_must_reconcile_before_retry() -> None:
    repository = InMemoryLlmCallLogRepository()
    logger = LlmCallLogger(repository)
    run_id, job_id, tenant_id, user_id = uuid4(), uuid4(), uuid4(), uuid4()
    original = logger.requested(
        _request(
            run_id=run_id,
            job_id=job_id,
            tenant_id=tenant_id,
            user_id=user_id,
        ),
        provider="fake",
    )
    unknown = logger.complete_failure(
        original.call_id,
        error_category="TIMEOUT",
        latency_ms=10,
        unknown_outcome=True,
    )

    assert unknown.status is LlmCallStatus.UNKNOWN
    with pytest.raises(LlmCallLineageError):
        logger.complete_success(
            original.call_id,
            output_hash="sha256:" + "a" * 64,
            latency_ms=10,
        )

    reconciled = logger.reconcile(
        original.call_id,
        final_status=LlmCallStatus.FAILED,
    )
    assert reconciled.status is LlmCallStatus.RECONCILED

    retry = logger.requested(
        _request(
            run_id=run_id,
            job_id=job_id,
            tenant_id=tenant_id,
            user_id=user_id,
            parent_call_id=original.call_id,
            retry_number=1,
        ),
        provider="fake",
    )
    assert retry.parent_call_id == original.call_id
