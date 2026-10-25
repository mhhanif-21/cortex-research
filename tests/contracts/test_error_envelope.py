"""
Tests for Standard Error Envelope schemas.
"""
import pytest
from uuid import uuid4
from pydantic import ValidationError
from contracts.api.v1.error_envelope import ErrorEnvelope, ErrorDetail, build_error_envelope
from contracts.errors import ErrorCode

def test_valid_envelope_accepted():
    """TC-001: valid envelope accepted."""
    corr_id = uuid4()
    envelope = build_error_envelope(
        code=ErrorCode.VALIDATION_ERROR,
        message="Invalid input",
        correlation_id=corr_id,
        details={"field": "email"}
    )
    assert envelope.error.code == "validation_error"
    assert envelope.error.message == "Invalid input"
    assert envelope.error.correlation_id == corr_id
    assert envelope.error.details == {"field": "email"}

def test_missing_correlation_rejected():
    """TC-002: missing correlation rejected."""
    with pytest.raises(ValidationError):
        # Directly instantiating without correlation_id to trigger Pydantic validation
        ErrorDetail(code="validation_error", message="Invalid input")
        
def test_invalid_correlation_format():
    """TC-002: invalid correlation rejected (must be UUID)."""
    with pytest.raises(ValidationError):
        build_error_envelope(
            code="validation_error",
            message="Invalid input",
            correlation_id="not-a-uuid"
        )

def test_details_accepts_structured_object():
    """TC-003: details accepts structured object."""
    envelope = build_error_envelope(
        code="conflict",
        message="Duplicate resource",
        correlation_id=uuid4(),
        details={"existing_id": "123", "meta": {"foo": "bar"}}
    )
    assert envelope.error.details["meta"]["foo"] == "bar"

def test_sensitive_details_redacted():
    """TC-004: sensitive fields are redacted safely."""
    envelope = build_error_envelope(
        code="internal_error",
        message="System failure",
        correlation_id=uuid4(),
        details={
            "user_id": "u-123",
            "api_key": "secret-key-123",
            "db_password": "my-password",
            "system_prompt": "You are an AI..."
        }
    )
    assert envelope.error.details["user_id"] == "u-123"
    assert envelope.error.details["api_key"] == "***REDACTED***"
    assert envelope.error.details["db_password"] == "***REDACTED***"
    assert envelope.error.details["system_prompt"] == "***REDACTED***"

def test_correlation_id_is_documented():
    """Regression test for BUG-S1-004: correlation_id must be documented."""
    field_info = ErrorDetail.model_fields.get("correlation_id")
    assert field_info is not None, "correlation_id field must exist"
    assert field_info.description is not None, "correlation_id must have a description for OpenAPI"
    assert "tracing" in field_info.description.lower() or "correlation" in field_info.description.lower()


def test_nested_redaction_copies_metadata_without_mutating_input():
    """Menyensor daftar bersarang tanpa mengubah input atau metadata publik."""
    details = {"items": [{"authorization": "fixture-value", "safe": 3}], "prompt": "fixture-prompt"}
    envelope = build_error_envelope("internal_error", "Failure", uuid4(), details)
    assert envelope.error.details == {
        "items": [{"authorization": "***REDACTED***", "safe": 3}], "prompt": "***REDACTED***",
    }
    assert details["items"][0]["authorization"] == "fixture-value"
