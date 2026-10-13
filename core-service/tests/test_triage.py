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

from core_service.domain.paper import Paper, PaperStatus
from core_service.domain.paper_repository import set_paper_repo
from core_service.domain.triage_service import set_triage_service, DefaultTriageService
from core_service.domain.settings_repository import set_settings_repo, SettingsRepository
from core_service.domain.quota_service import set_quota_service
from core_service.domain.exclusion_repository import set_exclusion_repo
from tests.support_fakes import MockExclusionRepository, MockPaperRepository, MockQuotaService
from contracts.api.v1 import UserSettings

class MockSettingsRepo(SettingsRepository):
    async def get_settings(self, tenant_id: str, user_id: str) -> UserSettings:
        return UserSettings(
            timezone="UTC",
            fetch_time="08:00",
            notification_time="09:00",
            personalization_config={"training_enabled": False}
        )
    async def update_settings(self, tenant_id, user_id, patch):
        pass

@pytest.fixture(autouse=True)
def setup_deps(monkeypatch):
    monkeypatch.setenv("UNDO_SECRET_KEY", "unit-test-undo-secret-0123456789abcdef")
    set_auth_deps(FakeTokenVerifier(), FakeMembershipRepo())
    repo = MockPaperRepository()
    # Seed a pending paper for tests
    repo.save(Paper(
        id="123e4567-e89b-12d3-a456-426614174000",
        tenant_id="t1",
        user_id="u1",
        arxiv_id="arxiv:1234",
        status=PaperStatus.PENDING_TRIAGE,
        version=1
    ))
    set_paper_repo(repo)
    
    settings_repo = MockSettingsRepo()
    set_settings_repo(settings_repo)
    
    quota_service = MockQuotaService(has_quota=True)
    set_quota_service(quota_service)
    
    exclusion_repo = MockExclusionRepository()
    set_exclusion_repo(exclusion_repo)
    
    set_triage_service(DefaultTriageService(repo, settings_repo, quota_service, exclusion_repo))
    yield
    set_auth_deps(None, None)
    set_paper_repo(None)
    set_settings_repo(None)
    set_quota_service(None)
    set_exclusion_repo(None)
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
