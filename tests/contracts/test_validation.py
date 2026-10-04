"""
Test for schema validation conventions.
"""
import pytest
from pydantic import ValidationError
from contracts.validation import ContractBaseModel

class DummySchema(ContractBaseModel):
    """A minimal dummy schema for testing validation helper."""
    name: str
    age: int

def test_valid_payload():
    """Verify that a valid payload is accepted."""
    schema = DummySchema(name="Agent", age=1)
    assert schema.name == "Agent"
    assert schema.age == 1

def test_invalid_payload_type():
    """Verify that an invalid payload type raises ValidationError."""
    with pytest.raises(ValidationError):
        # 'age' must be int, but we provide string
        DummySchema(name="Agent", age="old")

def test_forbid_extra_fields():
    """Verify that extra fields are forbidden by the strict config."""
    with pytest.raises(ValidationError):
        DummySchema(name="Agent", age=1, extra_field="not allowed")
