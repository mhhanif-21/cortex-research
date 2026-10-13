import pytest
import uuid
from tests.support_audit import AuditWriter
from tests.support_fakes import MockAuditRepository

@pytest.fixture
def repo():
    return MockAuditRepository()

@pytest.fixture
def writer(repo):
    return AuditWriter(repo)

def test_audit_event_requires_correlation_id(writer):
    with pytest.raises(ValueError, match="correlation_id is required"):
        writer.write_event(
            correlation_id="",
            event_type="access_granted",
            entity_type="paper"
        )

def test_secret_fields_redacted(writer, repo):
    metadata = {
        "user_action": "view_paper",
        "api_key": "sk-1234567890",
        "nested": {
            "token": "bearer xyz",
            "normal": "value"
        },
        "user_prompt": "please summarize this paper",
        "supabase_secret": "secret123"
    }
    
    correlation_id = str(uuid.uuid4())
    writer.write_event(
        correlation_id=correlation_id,
        event_type="test_event",
        entity_type="test",
        metadata=metadata
    )
    
    assert len(repo.events) == 1
    event = repo.events[0]
    
    assert event.correlation_id == correlation_id
    assert event.metadata["user_action"] == "view_paper"
    assert event.metadata["api_key"] == "***REDACTED***"
    assert event.metadata["nested"]["token"] == "***REDACTED***"
    assert event.metadata["nested"]["normal"] == "value"
    assert event.metadata["user_prompt"] == "***REDACTED***"
    assert event.metadata["supabase_secret"] == "***REDACTED***"

def test_writer_calls_repository(writer, repo):
    correlation_id = str(uuid.uuid4())
    writer.write_event(
        correlation_id=correlation_id,
        event_type="triage_applied",
        entity_type="paper",
        entity_id="paper-1",
        reason="manual override",
        actor_id="user-1",
        tenant_id="tenant-1"
    )
    
    assert len(repo.events) == 1
    event = repo.events[0]
    assert event.event_type == "triage_applied"
    assert event.entity_type == "paper"
    assert event.entity_id == "paper-1"
    assert event.reason == "manual override"
    assert event.actor_id == "user-1"
    assert event.tenant_id == "tenant-1"
    assert event.correlation_id == correlation_id
