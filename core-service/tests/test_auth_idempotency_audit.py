import pytest
import uuid
from fastapi.testclient import TestClient

from core_service.app import create_app
from core_service.api.dependencies import get_request_context, set_auth_deps, TokenVerifier, MembershipRepository
from contracts.context import RequestContext
from contracts.auth import Principal, TenantScope, Role, MembershipStatus
from tests.support_audit import AuditWriter
from tests.support_fakes import MockAuditRepository
from core_service.middleware.errors import ApplicationError

app = create_app()
client = TestClient(app)

class MockRevokedMembershipRepo(MembershipRepository):
    def get_principal(self, user_id: str):
        # Always return None, simulating a revoked or non-existent user
        return None

class MockValidMembershipRepo(MembershipRepository):
    def get_principal(self, user_id: str):
        # Return a valid user with tenant scope
        return Principal(user_id=user_id, scopes=[TenantScope(tenant_id="tenant-1", role=Role.OWNER, status=MembershipStatus.ACTIVE)])

class DummyTokenVerifier(TokenVerifier):
    def verify(self, token: str) -> str:
        if token == "invalid":
            from core_service.api.dependencies import InvalidTokenError
            raise InvalidTokenError()
        return "user-123"

@pytest.fixture(autouse=True)
def setup_auth():
    # Setup default valid auth
    set_auth_deps(DummyTokenVerifier(), MockValidMembershipRepo())
    yield
    # We could reset it if needed, but it's isolated per process usually
    
def test_unauthenticated_business_access():
    """Metric: unauthenticated_business_access = 0"""
    # 1. No token at all
    resp = client.get("/v1/papers", headers={"X-Correlation-ID": str(uuid.uuid4())})
    assert resp.status_code == 401
    
    # 2. Invalid token
    resp = client.get(
        "/v1/papers", 
        headers={
            "Authorization": "Bearer invalid",
            "X-Correlation-ID": str(uuid.uuid4())
        }
    )
    assert resp.status_code == 401

def test_revoked_membership_command_allowed():
    """Metric: revoked_membership_command_allowed = 0"""
    # Temporarily set repo to revoked
    set_auth_deps(DummyTokenVerifier(), MockRevokedMembershipRepo())
    
    resp = client.post(
        "/v1/papers/paper-1/triage",
        json={"action": "accept", "reason": "test"},
        headers={
            "Authorization": "Bearer valid",
            "X-Correlation-ID": str(uuid.uuid4()),
            "Idempotency-Key": "idempotency-key-12345"
        }
    )
    print(resp.json())
    # The get_tenant_id function in papers.py raises 401 if ctx.principal is None
    assert resp.status_code == 401
    assert resp.json()["error"]["message"] == "Authentication required"
    
    # Reset repo
    set_auth_deps(DummyTokenVerifier(), MockValidMembershipRepo())

def test_command_without_idempotency_allowed():
    """Metric: command_without_idempotency_allowed = 0"""
    resp = client.post(
        "/v1/papers/paper-1/triage",
        json={"action": "accept", "reason": "test"},
        headers={
            "Authorization": "Bearer valid",
            "X-Correlation-ID": str(uuid.uuid4())
            # Idempotency-Key omitted!
        }
    )
    assert resp.status_code == 422
    assert "idempotency-key" in resp.text.lower()

def test_command_without_correlation_allowed():
    """Metric: command_without_correlation_allowed = 0"""
    resp = client.post(
        "/v1/papers/paper-1/triage",
        json={"action": "accept", "reason": "test"},
        headers={
            "Authorization": "Bearer valid",
            "Idempotency-Key": "idempotency-key-12345"
            # X-Correlation-ID omitted!
        }
    )
    assert resp.status_code == 422
    assert "x-correlation-id" in resp.text.lower()

def test_audit_event_without_correlation():
    """Metric: audit_event_without_correlation = 0"""
    writer = AuditWriter(MockAuditRepository())
    with pytest.raises(ValueError, match="correlation_id is required"):
        writer.write_event(
            correlation_id="",
            event_type="test",
            entity_type="test"
        )

def test_secret_or_token_in_audit_metadata():
    """Metric: secret_or_token_in_audit_metadata = 0"""
    repo = MockAuditRepository()
    writer = AuditWriter(repo)
    writer.write_event(
        correlation_id=str(uuid.uuid4()),
        event_type="test",
        entity_type="test",
        metadata={
            "api_key": "secret_key_123",
            "password": "my_password",
            "user_prompt": "some prompt that should be hidden",
            "public_field": "visible"
        }
    )
    event = repo.events[0]
    assert event.metadata["api_key"] == "***REDACTED***"
    assert event.metadata["password"] == "***REDACTED***"
    assert event.metadata["user_prompt"] == "***REDACTED***"
    assert event.metadata["public_field"] == "visible"
