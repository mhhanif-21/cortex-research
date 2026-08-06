"""Focused S5-T06 tests for lineage, status transitions, and redaction."""

import asyncio
from uuid import uuid4

import pytest

from compute_worker.domain.llm_lineage import (
    InMemoryLlmCallLogRepository,
    LlmCallLineageError,
    LlmCallStatus,
    ValidationStatus,
)
from compute_worker.domain.llm_port import (
    LlmCallContext,
    LlmError,
    LlmErrorCode,
    LlmRequest,
    LlmResponse,
    ReportGenerationPort,
)
from compute_worker.service.llm_call_logging import (
    LlmCallLogger,
    LoggedReportGenerationPort,
    REDACTED_VALUE,
    redact_metadata,
)


def _request(*, retry_number: int = 0, parent_call_id=None) -> LlmRequest:
    context = LlmCallContext(
        run_id=uuid4(),
        job_id=uuid4(),
        node_id="3_write",
        call_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        attempt=1,
        prompt_version="report-v1.0",
        model_version="fake-model",
        schema_version="1.0",
        input_hash="",
        prompt_id="report.write_report",
        parent_call_id=parent_call_id,
        retry_number=retry_number,
    )
    return LlmRequest(
        system_instruction="Trusted instruction.",
        user_content="Sensitive paper content.",
        schema_id="report-draft-output",
        schema_version="1.0",
        context=context,
    )


class _SuccessProvider(ReportGenerationPort):
    async def generate(self, request: LlmRequest):
        return LlmResponse.from_text("{\"ok\": true}", latency_ms=3, model="fake-model")


class _ErrorProvider(ReportGenerationPort):
    def __init__(self, code: LlmErrorCode):
        self.code = code

    async def generate(self, request: LlmRequest):
        return LlmError.from_code(self.code, "secret prompt response api_key=do-not-log")


class _RaisesTimeoutProvider(ReportGenerationPort):
    async def generate(self, request: LlmRequest):
        raise asyncio.TimeoutError("raw prompt must not be logged")


def test_redaction_removes_sensitive_nested_metadata():
    safe = redact_metadata(
        {
            "node": "3_write",
            "api_key": "sk-secret",
            "nested": {"user_prompt": "paper text", "normal": "kept"},
            "reasoning_trace": ["hidden reasoning"],
        }
    )

    assert safe["node"] == "3_write"
    assert safe["api_key"] == REDACTED_VALUE
    assert safe["nested"]["user_prompt"] == REDACTED_VALUE
    assert safe["nested"]["normal"] == "kept"
    assert safe["reasoning_trace"] == REDACTED_VALUE


def test_lineage_record_contains_hashes_but_no_raw_prompt_or_response():
    repository = InMemoryLlmCallLogRepository()
    logger = LlmCallLogger(repository)
    request = _request()

    record = logger.requested(
        request,
        provider="gemini",
        metadata={"api_key": "secret", "safe": "value"},
    )

    assert record.status is LlmCallStatus.REQUESTED
    assert record.input_hash.startswith("sha256:")
    assert record.prompt_hash.startswith("sha256:")
    assert record.redacted_metadata["api_key"] == REDACTED_VALUE
    serialized = repr(record)
    assert request.system_instruction not in serialized
    assert request.user_content not in serialized


def test_logger_rejects_invalid_status_transition():
    repository = InMemoryLlmCallLogRepository()
    logger = LlmCallLogger(repository)
    record = logger.requested(_request(), provider="gemini")
    logger.complete_success(record.call_id, output_hash="sha256:" + "a" * 64, latency_ms=1)

    with pytest.raises(LlmCallLineageError, match="invalid call status transition"):
        logger.complete_failure(
            record.call_id,
            error_category="TIMEOUT",
            latency_ms=1,
        )


def test_unknown_must_be_reconciled_before_retry():
    repository = InMemoryLlmCallLogRepository()
    logger = LlmCallLogger(repository)
    original = logger.requested(_request(), provider="gemini")
    unknown = logger.complete_failure(
        original.call_id,
        error_category="TIMEOUT",
        latency_ms=10,
        unknown_outcome=True,
    )

    assert unknown.status is LlmCallStatus.UNKNOWN
    with pytest.raises(LlmCallLineageError, match="invalid call status transition"):
        logger.complete_success(
            original.call_id,
            output_hash="sha256:" + "b" * 64,
            latency_ms=10,
        )

    with pytest.raises(ValueError, match="successful reconciliation requires output_hash"):
        logger.reconcile(original.call_id, final_status=LlmCallStatus.SUCCEEDED)

    reconciled = logger.reconcile(
        original.call_id,
        final_status=LlmCallStatus.FAILED,
    )
    assert reconciled.status is LlmCallStatus.RECONCILED
    assert reconciled.reconciled_status is LlmCallStatus.FAILED


def test_retry_call_has_new_id_and_parent_lineage():
    repository = InMemoryLlmCallLogRepository()
    logger = LlmCallLogger(repository)
    original = logger.requested(_request(), provider="gemini")
    logger.complete_failure(
        original.call_id,
        error_category="TIMEOUT",
        latency_ms=10,
        unknown_outcome=True,
    )

    retry_request = _request(retry_number=1, parent_call_id=original.call_id)
    retry = logger.requested(retry_request, provider="gemini")

    assert retry.call_id != original.call_id
    assert retry.parent_call_id == original.call_id
    assert retry.retry_number == 1


def test_validation_findings_and_evidence_are_attached_without_status_mutation():
    repository = InMemoryLlmCallLogRepository()
    logger = LlmCallLogger(repository)
    record = logger.requested(_request(), provider="gemini")

    updated = logger.record_validation(
        record.call_id,
        status=ValidationStatus.PARTIAL,
        finding_codes=["COMPARATOR_MISSING"],
        evidence_refs=["evidence-001"],
    )

    assert updated.status is LlmCallStatus.REQUESTED
    assert updated.validation_status is ValidationStatus.PARTIAL
    assert updated.validation_finding_codes == ("COMPARATOR_MISSING",)
    assert updated.evidence_refs == ("evidence-001",)


def test_logged_provider_success_writes_requested_then_succeeded():
    repository = InMemoryLlmCallLogRepository()
    logger = LlmCallLogger(repository)
    provider = LoggedReportGenerationPort(
        _SuccessProvider(), logger, provider_name="fake"
    )
    request = _request()

    result = asyncio.run(provider.generate(request))
    record = repository.get(request.context.call_id)

    assert isinstance(result, LlmResponse)
    assert record is not None
    assert record.status is LlmCallStatus.SUCCEEDED
    assert record.output_hash == result.output_hash
    assert record.provider == "fake"


@pytest.mark.parametrize(
    ("code", "expected_status"),
    [
        (LlmErrorCode.QUOTA_EXHAUSTED, LlmCallStatus.FAILED),
        (LlmErrorCode.UNKNOWN, LlmCallStatus.UNKNOWN),
        (LlmErrorCode.TIMEOUT, LlmCallStatus.UNKNOWN),
    ],
)
def test_logged_provider_error_status_is_safe(code, expected_status):
    repository = InMemoryLlmCallLogRepository()
    logger = LlmCallLogger(repository)
    provider = LoggedReportGenerationPort(
        _ErrorProvider(code), logger, provider_name="fake"
    )
    request = _request()

    result = asyncio.run(provider.generate(request))
    record = repository.get(request.context.call_id)

    assert isinstance(result, LlmError)
    assert record is not None
    assert record.status is expected_status
    assert record.error_category == code.value
    assert "secret" not in repr(record)
    assert "api_key" not in repr(record)


def test_timeout_exception_is_unknown_without_exception_payload():
    repository = InMemoryLlmCallLogRepository()
    logger = LlmCallLogger(repository)
    provider = LoggedReportGenerationPort(
        _RaisesTimeoutProvider(), logger, provider_name="fake"
    )
    request = _request()

    result = asyncio.run(provider.generate(request))
    record = repository.get(request.context.call_id)

    assert isinstance(result, LlmError)
    assert result.code is LlmErrorCode.TIMEOUT
    assert record is not None
    assert record.status is LlmCallStatus.UNKNOWN
    assert "raw prompt" not in repr(record)
