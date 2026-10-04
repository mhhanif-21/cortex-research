from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from core_service.app import create_app
from core_service.domain.sync_resolver import SyncResolver, set_sync_resolver
from contracts.api.v1.sync import SyncBatch, SyncBatchResult, SyncResult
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

class FakeSyncResolver(SyncResolver):
    def apply_batch(self, tenant_id: str, user_id: str, batch: SyncBatch) -> SyncBatchResult:
        results = []
        for mut in batch.mutations:
            if mut.client_mutation_id == "00000000-0000-0000-0000-000000000000":
                results.append(SyncResult(client_mutation_id=mut.client_mutation_id, status="duplicate"))
            elif mut.base_version < 5:
                results.append(SyncResult(
                    client_mutation_id=mut.client_mutation_id, 
                    status="conflict",
                    server_version=mut.base_version + 1,
                    conflict={"detail": "Server has newer version"}
                ))
            else:
                results.append(SyncResult(client_mutation_id=mut.client_mutation_id, status="applied", server_version=mut.base_version))
                
        return SyncBatchResult(results=results)

@pytest.fixture(autouse=True)
def setup_deps():
    set_auth_deps(FakeTokenVerifier(), FakeMembershipRepo())
    set_sync_resolver(FakeSyncResolver())
    yield
    set_auth_deps(None, None)
    set_sync_resolver(None)

client = TestClient(app)

def test_sync_empty_batch_rejected():
    resp = client.post(
        "/v1/sync/mutations",
        headers={
            "X-Correlation-ID": str(uuid4()), 
            "Idempotency-Key": str(uuid4()), 
            "Authorization": "Bearer valid"
        },
        json={"mutations": []}
    )
    assert resp.status_code == 422
    assert "mutations" in resp.text

def test_sync_batch_over_100_rejected():
    mutations = [
        {
            "client_mutation_id": str(uuid4()),
            "resource_type": "paper",
            "resource_id": str(uuid4()),
            "operation": "update",
            "base_version": 1
        } for _ in range(101)
    ]
    resp = client.post(
        "/v1/sync/mutations",
        headers={
            "X-Correlation-ID": str(uuid4()), 
            "Idempotency-Key": str(uuid4()), 
            "Authorization": "Bearer valid"
        },
        json={"mutations": mutations}
    )
    assert resp.status_code == 422
    assert "mutations" in resp.text

def test_sync_invalid_base_version_rejected():
    resp = client.post(
        "/v1/sync/mutations",
        headers={
            "X-Correlation-ID": str(uuid4()), 
            "Idempotency-Key": str(uuid4()), 
            "Authorization": "Bearer valid"
        },
        json={"mutations": [{
            "client_mutation_id": str(uuid4()),
            "resource_type": "paper",
            "resource_id": str(uuid4()),
            "operation": "update",
            "base_version": 0
        }]}
    )
    assert resp.status_code == 422
    assert "base_version" in resp.text

def test_sync_valid_batch():
    m1_id = str(uuid4())
    m2_id = "00000000-0000-0000-0000-000000000000"
    m3_id = str(uuid4())
    resp = client.post(
        "/v1/sync/mutations",
        headers={
            "X-Correlation-ID": str(uuid4()), 
            "Idempotency-Key": str(uuid4()), 
            "Authorization": "Bearer valid"
        },
        json={"mutations": [
            {
                "client_mutation_id": m1_id,
                "resource_type": "paper",
                "resource_id": str(uuid4()),
                "operation": "update",
                "base_version": 5
            },
            {
                "client_mutation_id": m2_id,
                "resource_type": "paper",
                "resource_id": str(uuid4()),
                "operation": "update",
                "base_version": 5
            },
            {
                "client_mutation_id": m3_id,
                "resource_type": "paper",
                "resource_id": str(uuid4()),
                "operation": "update",
                "base_version": 1
            }
        ]}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["results"]) == 3
    assert data["results"][0]["client_mutation_id"] == m1_id
    assert data["results"][0]["status"] == "applied"
    
    assert data["results"][1]["client_mutation_id"] == m2_id
    assert data["results"][1]["status"] == "duplicate"
    
    assert data["results"][2]["client_mutation_id"] == m3_id
    assert data["results"][2]["status"] == "conflict"
    assert data["results"][2]["server_version"] == 2
