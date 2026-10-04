"""
tests/contracts/test_context.py
Tests for context primitives (Correlation ID, Idempotency Key, Request Context).
"""
import pytest
from uuid import uuid4
from pydantic import ValidationError
from contracts.context import RequestContext
from contracts.auth import Principal

def test_valid_context_accepted():
    """TC-001 & TC-004: Valid correlation ID and idempotency key are accepted."""
    corr_id = uuid4()
    idem_key = "idempotency-key-12345"
    
    ctx = RequestContext(
        correlation_id=corr_id,
        idempotency_key=idem_key
    )
    
    assert ctx.correlation_id == corr_id
    assert ctx.idempotency_key == idem_key
    assert ctx.principal is None

def test_invalid_correlation_id_rejected():
    """TC-002: Invalid correlation ID rejected (non-UUID)."""
    with pytest.raises(ValidationError) as exc_info:
        RequestContext(
            correlation_id="not-a-uuid",
            idempotency_key="idempotency-key-12345"
        )
    assert "correlation_id" in str(exc_info.value)

def test_short_idempotency_key_rejected():
    """TC-003: Idempotency key less than 16 chars rejected."""
    with pytest.raises(ValidationError) as exc_info:
        RequestContext(
            correlation_id=uuid4(),
            idempotency_key="short"
        )
    assert "idempotency_key" in str(exc_info.value)

def test_long_idempotency_key_rejected():
    """TC-003-b: Idempotency key more than 128 chars rejected."""
    with pytest.raises(ValidationError) as exc_info:
        RequestContext(
            correlation_id=uuid4(),
            idempotency_key="A" * 129
        )
    assert "idempotency_key" in str(exc_info.value)

def test_idempotency_key_stripping_validation():
    """Ensures that keys that are too short after stripping whitespace are rejected."""
    with pytest.raises(ValidationError) as exc_info:
        RequestContext(
            correlation_id=uuid4(),
            idempotency_key="      short       "
        )
    assert "idempotency_key" in str(exc_info.value)

def test_context_propagation():
    """Ensure principal/actor metadata is preserved."""
    principal = Principal(user_id=str(uuid4()))
    ctx = RequestContext(
        correlation_id=uuid4(),
        idempotency_key="idempotency-key-12345",
        principal=principal,
        client_mutation_id="mut-001"
    )
    assert ctx.principal.user_id == principal.user_id
    assert ctx.client_mutation_id == "mut-001"
