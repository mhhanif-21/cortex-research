from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from core_service.app import create_app
from core_service.domain.triage_service import TriageService, set_triage_service
from contracts.api.v1 import TriageRequest, TriageResult
from contracts.auth import Principal, TenantScope, Role, MembershipStatus
from core_service.api.dependencies import set_auth_deps, TokenVerifier, MembershipRepository, InvalidTokenError

app = create_app()

class FakeTokenVerifier(TokenVerifier):
    def verify(self, token: str) -> str:
        if token == "valid": return "u1"
        raise InvalidTokenError()

class FakeMembershipRepo(MembershipRepository):
    def get_principal(self, user_id: str):
        if user_id == "u1":
            return Principal(
                user_id=user_id,
                scopes=[TenantScope(tenant_id="t1", role=Role.OWNER, status=MembershipStatus.ACTIVE)]
            )
        return None

class FakeTriageService(TriageService):
    def triage_paper(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        request: TriageRequest,
        idempotency_key: str
    ) -> TriageResult:
        return TriageResult(
            paper_id=paper_id,
            action=request.action,
            interest_score=request.interest_score,
            score_source=request.score_source,
            version=request.base_version + 1 if request.base_version else 2
        )

@pytest.fixture(autouse=True)
def setup_deps():
    set_auth_deps(FakeTokenVerifier(), FakeMembershipRepo())
    set_triage_service(FakeTriageService())
    yield
    set_auth_deps(None, None)
    set_triage_service(None)

client = TestClient(app)

def test_triage_missing_idempotency():
    resp = client.post(
        "/v1/papers/123e4567-e89b-12d3-a456-426614174000/triage",
        headers={"X-Correlation-ID": str(uuid4()), "Authorization": "Bearer valid"},
        json={"action": "accept"}
    )
    assert resp.status_code == 422
    assert "Idempotency-Key" in resp.text

def test_triage_invalid_action():
    resp = client.post(
        "/v1/papers/123e4567-e89b-12d3-a456-426614174000/triage",
        headers={
            "X-Correlation-ID": str(uuid4()), 
            "Idempotency-Key": str(uuid4()), 
            "Authorization": "Bearer valid"
        },
        json={"action": "unknown"}
    )
    assert resp.status_code == 422

def test_triage_invalid_score():
    resp = client.post(
        "/v1/papers/123e4567-e89b-12d3-a456-426614174000/triage",
        headers={
            "X-Correlation-ID": str(uuid4()), 
            "Idempotency-Key": str(uuid4()), 
            "Authorization": "Bearer valid"
        },
        json={"action": "accept", "interest_score": 11}
    )
    assert resp.status_code == 422
    assert "interest_score" in resp.text

def test_triage_success():
    resp = client.post(
        "/v1/papers/123e4567-e89b-12d3-a456-426614174000/triage",
        headers={
            "X-Correlation-ID": str(uuid4()), 
            "Idempotency-Key": str(uuid4()), 
            "Authorization": "Bearer valid"
        },
        json={"action": "accept", "interest_score": 5, "score_source": "manual", "base_version": 1}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["action"] == "accept"
    assert data["interest_score"] == 5
    assert data["version"] == 2
