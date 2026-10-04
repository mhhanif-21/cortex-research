import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone
from core_service.app import create_app
from core_service.api.reports import repo as report_repo
from core_service.domain.library import ReportSummary
from tests.test_auth_dependency import set_auth_deps, FakeTokenVerifier, FakeMembershipRepo

from contracts.auth import Principal, TenantScope, Role, MembershipStatus

app = create_app()
client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_deps():
    verifier = FakeTokenVerifier()
    repo = FakeMembershipRepo()
    
    verifier.valid_tokens["valid-token-u1"] = "u1"
    repo.principals["u1"] = Principal(
        user_id="u1",
        scopes=[TenantScope(tenant_id="t1", role=Role.OWNER, status=MembershipStatus.ACTIVE)]
    )
    
    set_auth_deps(verifier, repo)
    # Clear repo state
    report_repo.reports.clear()
    yield
    set_auth_deps(None, None)

def test_tc001_delete_report_requires_auth():
    # Missing authorization header
    response = client.delete(
        "/v1/reports/r1",
        headers={"X-Correlation-ID": "12345678-1234-5678-1234-567812345678"}
    )
    assert response.status_code == 401

def test_tc002_scoped_report_soft_deleted():
    # Setup report
    dt = datetime(2024, 1, 10, tzinfo=timezone.utc)
    report_repo.save(ReportSummary(
        id="r1", tenant_id="t1", user_id="u1", paper_id="p1", 
        title="Test Report", content_markdown="...", generated_at=dt
    ))
    
    # Delete report
    response = client.delete(
        "/v1/reports/r1",
        headers={
            "Authorization": "Bearer valid-token-u1",
            "X-Tenant-ID": "t1",
            "X-Idempotency-Key": "req-1",
            "X-Correlation-ID": "12345678-1234-5678-1234-567812345678"
        }
    )
    assert response.status_code == 204
    
    # Verify soft delete
    report = report_repo.reports["r1"]
    assert report.deleted_at is not None

def test_tc003_cross_tenant_report_not_found():
    dt = datetime(2024, 1, 10, tzinfo=timezone.utc)
    # Report belongs to t2
    report_repo.save(ReportSummary(
        id="r2", tenant_id="t2", user_id="u2", paper_id="p2", 
        title="Test Report", content_markdown="...", generated_at=dt
    ))
    
    response = client.delete(
        "/v1/reports/r2",
        headers={
            "Authorization": "Bearer valid-token-u1",
            "X-Tenant-ID": "t1",
            "X-Correlation-ID": "12345678-1234-5678-1234-567812345678"
        }
    )
    assert response.status_code == 404

def test_tc004_duplicate_delete_idempotent():
    dt = datetime(2024, 1, 10, tzinfo=timezone.utc)
    report_repo.save(ReportSummary(
        id="r1", tenant_id="t1", user_id="u1", paper_id="p1", 
        title="Test Report", content_markdown="...", generated_at=dt
    ))
    
    headers = {
        "Authorization": "Bearer valid-token-u1",
        "X-Tenant-ID": "t1",
        "X-Idempotency-Key": "req-1",
        "X-Correlation-ID": "12345678-1234-5678-1234-567812345678"
    }
    
    # First delete
    res1 = client.delete("/v1/reports/r1", headers=headers)
    assert res1.status_code == 204
    
    # Second delete (duplicate) should return 204
    res2 = client.delete("/v1/reports/r1", headers=headers)
    assert res2.status_code == 204
