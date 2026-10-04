from datetime import datetime, timezone
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from core_service.app import create_app
from core_service.domain.job_repository import JobRepository, set_job_repo
from contracts.api.v1.jobs import Job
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

class FakeJobRepository(JobRepository):
    def get_job(self, tenant_id: str, job_id: str):
        if tenant_id == "t1" and job_id == "job-123":
            return Job(
                job_id="job-123",
                job_type="export",
                status="completed",
                attempt_count=1,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc)
            )
        return None

@pytest.fixture(autouse=True)
def setup_deps():
    set_auth_deps(FakeTokenVerifier(), FakeMembershipRepo())
    set_job_repo(FakeJobRepository())
    yield
    set_auth_deps(None, None)
    set_job_repo(None)

client = TestClient(app)

def test_get_job_no_auth():
    resp = client.get("/v1/jobs/job-123", headers={"X-Correlation-ID": str(uuid4())})
    assert resp.status_code == 401

def test_get_job_not_found_or_wrong_tenant():
    # Attempting to fetch a job that doesn't exist for this tenant
    resp = client.get("/v1/jobs/job-999", headers={"Authorization": "Bearer valid", "X-Correlation-ID": str(uuid4())})
    assert resp.status_code == 404
    data = resp.json()
    assert data["error"]["code"] == "not_found"

def test_get_job_success():
    resp = client.get("/v1/jobs/job-123", headers={"Authorization": "Bearer valid", "X-Correlation-ID": str(uuid4())})
    assert resp.status_code == 200
    data = resp.json()
    assert data["job_id"] == "job-123"
    assert data["job_type"] == "export"
    assert data["status"] == "completed"
    assert data["attempt_count"] == 1
    assert "created_at" in data
    assert "updated_at" in data
