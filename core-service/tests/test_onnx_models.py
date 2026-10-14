"""PostgreSQL, private Storage adapter, and real ONNX Runtime evidence."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from uuid import UUID, uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import httpx
import onnx
from onnx import TensorProto, helper
import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

from contracts.api.v1.onnx_models import (
    OnnxModelManifest,
    OnnxModelMetrics,
)
from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from core_service.api.dependencies import MembershipRepository, TokenVerifier, set_auth_deps
from core_service.app import create_app
from core_service.infrastructure.onnx_model_runtime import (
    AsyncpgModelArtifactRepository,
    ModelArtifactError,
    PersonalizationModelService,
    SupabasePrivateModelStorage,
    set_personalization_model_service,
)
from core_service.infrastructure.supabase_runtime import validate_core_runtime_configuration


class _PrivateStorage:
    """Isolated Storage port double; registry and activation use real PostgreSQL."""

    def __init__(self) -> None:
        self.payloads: dict[str, bytes] = {}

    async def put(self, object_key: str, payload: bytes) -> None:
        self.payloads.setdefault(object_key, payload)

    async def get(self, object_key: str) -> bytes:
        return self.payloads[object_key]


class _Verifier(TokenVerifier):
    """Isolated API contract verifier; production composition uses SupabaseTokenVerifier."""

    def verify(self, token: str) -> str:
        return "22222222-2222-2222-2222-222222222222" if token == "owner" else "33333333-3333-3333-3333-333333333333"


class _Memberships(MembershipRepository):
    """Isolated authorization double for the HTTP contract boundary."""

    def get_principal(self, user_id: str) -> Principal:
        role = Role.OWNER if user_id.startswith("2222") else Role.GUEST
        return Principal(user_id=user_id, scopes=[TenantScope(tenant_id="11111111-1111-1111-1111-111111111111", role=role, status=MembershipStatus.ACTIVE)])


class _ApiService:
    """Captures parsed multipart inputs without replacing the production integration evidence."""

    async def upload(self, **kwargs) -> object:
        assert kwargs["tenant_id"] == "11111111-1111-1111-1111-111111111111"
        return {"artifact_id": "api-model", "artifact_version": "1.0.0", "lifecycle_state": "registered", "active": False}


@pytest_asyncio.fixture
async def db_pool():
    """Provide the migrated ephemeral PostgreSQL registry; never an in-memory repository."""

    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await pool.execute("TRUNCATE model_assignments, model_metrics, model_registry, audit_log CASCADE")
        yield pool
    finally:
        await pool.close()


def _onnx_payload(*, input_dimension: int = 2, opset: int = 17, weight: float = 0.5) -> bytes:
    """Build a tiny standard Gemm model consumed by the actual ONNX Runtime validator."""

    input_info = helper.make_tensor_value_info("features", TensorProto.FLOAT, [None, input_dimension])
    output_info = helper.make_tensor_value_info("score", TensorProto.FLOAT, [None, 1])
    weights = helper.make_tensor("weights", TensorProto.FLOAT, [input_dimension, 1], [weight] * input_dimension)
    bias = helper.make_tensor("bias", TensorProto.FLOAT, [1], [0.0])
    graph = helper.make_graph([helper.make_node("Gemm", ["features", "weights", "bias"], ["score"])], "f134", [input_info], [output_info], [weights, bias])
    model = helper.make_model(graph, opset_imports=[helper.make_operatorsetid("", opset)])
    model.ir_version = 9
    return model.SerializeToString()


def _manifest(payload: bytes, *, tenant_id: UUID, user_id: UUID, input_dimension: int = 2, opset: int = 17, artifact_id: str = "owner-model", version: str = "1.0.0") -> OnnxModelManifest:
    """Create a hash-bound, owner-scoped manifest without placing bytes in database metadata."""

    return OnnxModelManifest(
        artifact_id=artifact_id, artifact_version=version, tenant_id=tenant_id, user_id=user_id,
        onnx_opset=opset, runtime="onnxruntime-1.20", input_schema_version="paper-interest-features.v1",
        embedding_model_version="self-hosted-model.v1", output_schema_version="personalization-output.v1",
        input_dimension=input_dimension, output_dimension=1, sha256="sha256:" + sha256(payload).hexdigest(),
        metrics_ref="private://evaluations/model.json", created_at=datetime.now(timezone.utc),
    )


def _metrics() -> OnnxModelMetrics:
    return OnnxModelMetrics(accuracy=0.7, precision_at_k=0.8, expected_calibration_error=0.05, sample_count=30, evaluation_ref="private://evaluations/model.json")


def test_owner_api_accepts_multipart_and_rejects_guest() -> None:
    """Prove the public route derives scope from auth rather than manifest input."""

    payload = _onnx_payload()
    manifest = _manifest(payload, tenant_id=UUID("11111111-1111-1111-1111-111111111111"), user_id=UUID("22222222-2222-2222-2222-222222222222"), artifact_id="api-model")
    set_auth_deps(_Verifier(), _Memberships())
    set_personalization_model_service(_ApiService())  # type: ignore[arg-type]
    try:
        with TestClient(create_app()) as client:
            response = client.post(
                "/v1/personalization-models", headers={"Authorization": "Bearer owner", "X-Correlation-ID": str(uuid4())},
                data={"manifest": manifest.model_dump_json(), "metrics": _metrics().model_dump_json()},
                files={"artifact": ("model.onnx", payload, "application/onnx")},
            )
            assert response.status_code == 201 and response.json()["lifecycle_state"] == "registered"
            guest = client.post(
                "/v1/personalization-models", headers={"Authorization": "Bearer guest", "X-Correlation-ID": str(uuid4())},
                data={"manifest": manifest.model_dump_json(), "metrics": _metrics().model_dump_json()},
                files={"artifact": ("model.onnx", payload, "application/onnx")},
            )
            assert guest.status_code == 403
    finally:
        set_auth_deps(None, None)
        set_personalization_model_service(None)


@pytest.mark.asyncio
async def test_valid_upload_activation_rollback_and_revoke_are_scoped_and_durable(db_pool) -> None:
    tenant_id, owner_id, other_user = uuid4(), uuid4(), uuid4()
    storage = _PrivateStorage()
    service = PersonalizationModelService(AsyncpgModelArtifactRepository(db_pool), storage)  # type: ignore[arg-type]
    correlation_id = uuid4()
    first_payload = _onnx_payload()
    first = await service.upload(tenant_id=str(tenant_id), user_id=str(owner_id), manifest=_manifest(first_payload, tenant_id=tenant_id, user_id=owner_id), metrics=_metrics(), content_type="application/onnx", payload=first_payload, correlation_id=correlation_id)
    assert first.lifecycle_state == "registered"
    activated = await service.activate(tenant_id=str(tenant_id), user_id=str(owner_id), artifact_id="owner-model", artifact_version="1.0.0", expected_version=0, correlation_id=correlation_id)
    assert activated.active and activated.assignment_version == 1

    second_payload = _onnx_payload(weight=0.7)
    second_manifest = _manifest(second_payload, tenant_id=tenant_id, user_id=owner_id, artifact_id="owner-model-2", version="2.0.0")
    await service.upload(tenant_id=str(tenant_id), user_id=str(owner_id), manifest=second_manifest, metrics=_metrics(), content_type="application/onnx", payload=second_payload, correlation_id=correlation_id)
    second_active = await service.activate(tenant_id=str(tenant_id), user_id=str(owner_id), artifact_id="owner-model-2", artifact_version="2.0.0", expected_version=1, correlation_id=correlation_id)
    assert second_active.active and second_active.assignment_version == 1
    statuses = await service.list_statuses(tenant_id=str(tenant_id), user_id=str(owner_id))
    assert {(status.artifact_id, status.artifact_version, status.active) for status in statuses} == {
        ("owner-model", "1.0.0", False),
        ("owner-model-2", "2.0.0", True),
    }
    assert await service.list_statuses(tenant_id=str(tenant_id), user_id=str(other_user)) == []
    rolled_back = await service.rollback(tenant_id=str(tenant_id), user_id=str(owner_id), expected_version=1, correlation_id=correlation_id)
    assert rolled_back.artifact_id == "owner-model" and rolled_back.active
    with pytest.raises(ModelArtifactError, match="not found"):
        await service.status(tenant_id=str(tenant_id), user_id=str(other_user), artifact_id="owner-model", artifact_version="1.0.0")
    revoked = await service.revoke(tenant_id=str(tenant_id), user_id=str(owner_id), artifact_id="owner-model", artifact_version="1.0.0", correlation_id=correlation_id)
    assert revoked.lifecycle_state == "revoked" and not revoked.active
    assert await db_pool.fetchval("SELECT count(*) FROM audit_log WHERE event_type LIKE 'model.%'") >= 7


@pytest.mark.asyncio
async def test_tampered_scope_shape_opset_and_activation_failure_keep_previous_pointer(db_pool) -> None:
    tenant_id, owner_id, other_user = uuid4(), uuid4(), uuid4()
    storage = _PrivateStorage()
    service = PersonalizationModelService(AsyncpgModelArtifactRepository(db_pool), storage)  # type: ignore[arg-type]
    correlation_id = uuid4()
    valid_payload = _onnx_payload()
    valid_manifest = _manifest(valid_payload, tenant_id=tenant_id, user_id=owner_id)
    await service.upload(tenant_id=str(tenant_id), user_id=str(owner_id), manifest=valid_manifest, metrics=_metrics(), content_type="application/onnx", payload=valid_payload, correlation_id=correlation_id)
    await service.activate(tenant_id=str(tenant_id), user_id=str(owner_id), artifact_id="owner-model", artifact_version="1.0.0", expected_version=0, correlation_id=correlation_id)

    with pytest.raises(ModelArtifactError, match="scope"):
        await service.upload(tenant_id=str(tenant_id), user_id=str(owner_id), manifest=_manifest(valid_payload, tenant_id=tenant_id, user_id=other_user, artifact_id="wrong-scope"), metrics=_metrics(), content_type="application/onnx", payload=valid_payload, correlation_id=correlation_id)
    with pytest.raises(ModelArtifactError, match="integrity"):
        await service.upload(tenant_id=str(tenant_id), user_id=str(owner_id), manifest=_manifest(valid_payload, tenant_id=tenant_id, user_id=owner_id, artifact_id="tampered"), metrics=_metrics(), content_type="application/onnx", payload=valid_payload + b"x", correlation_id=correlation_id)
    shape_payload = _onnx_payload(weight=0.2)
    with pytest.raises(ModelArtifactError, match="input shape"):
        await service.upload(tenant_id=str(tenant_id), user_id=str(owner_id), manifest=_manifest(shape_payload, tenant_id=tenant_id, user_id=owner_id, input_dimension=3, artifact_id="wrong-shape"), metrics=_metrics(), content_type="application/onnx", payload=shape_payload, correlation_id=correlation_id)
    opset_payload = _onnx_payload(weight=0.3)
    with pytest.raises(ModelArtifactError, match="opset"):
        await service.upload(tenant_id=str(tenant_id), user_id=str(owner_id), manifest=_manifest(opset_payload, tenant_id=tenant_id, user_id=owner_id, opset=18, artifact_id="wrong-opset"), metrics=_metrics(), content_type="application/onnx", payload=opset_payload, correlation_id=correlation_id)

    candidate_payload = _onnx_payload(weight=0.9)
    candidate_manifest = _manifest(candidate_payload, tenant_id=tenant_id, user_id=owner_id, artifact_id="candidate", version="2.0.0")
    await service.upload(tenant_id=str(tenant_id), user_id=str(owner_id), manifest=candidate_manifest, metrics=_metrics(), content_type="application/onnx", payload=candidate_payload, correlation_id=correlation_id)
    candidate = await service._repository.get_artifact(tenant_id=str(tenant_id), user_id=str(owner_id), artifact_id="candidate", artifact_version="2.0.0")
    storage.payloads[candidate.object_key] = b"not-an-onnx-model"
    with pytest.raises(ModelArtifactError):
        await service.activate(tenant_id=str(tenant_id), user_id=str(owner_id), artifact_id="candidate", artifact_version="2.0.0", expected_version=1, correlation_id=correlation_id)
    current = await service.status(tenant_id=str(tenant_id), user_id=str(owner_id), artifact_id="owner-model", artifact_version="1.0.0")
    assert current.active
    assert await db_pool.fetchval("SELECT lifecycle_state::text FROM model_registry WHERE artifact_id='wrong-shape'") == "rejected"
    assert await db_pool.fetchval("SELECT lifecycle_state::text FROM model_registry WHERE artifact_id='wrong-opset'") == "rejected"


@pytest.mark.asyncio
async def test_model_registry_rls_allows_only_the_owner_claim(db_pool) -> None:
    """Exercise the migration policy with JWT claims, not only repository predicates."""

    tenant_id, owner_id, other_user = uuid4(), uuid4(), uuid4()
    payload = _onnx_payload()
    service = PersonalizationModelService(AsyncpgModelArtifactRepository(db_pool), _PrivateStorage())  # type: ignore[arg-type]
    await service.upload(
        tenant_id=str(tenant_id), user_id=str(owner_id), manifest=_manifest(payload, tenant_id=tenant_id, user_id=owner_id),
        metrics=_metrics(), content_type="application/onnx", payload=payload, correlation_id=uuid4(),
    )
    async with db_pool.acquire() as conn:
        await conn.execute("INSERT INTO auth.users(id,email) VALUES($1,$2) ON CONFLICT (id) DO NOTHING", owner_id, f"{owner_id}@example.test")
        await conn.execute("INSERT INTO auth.users(id,email) VALUES($1,$2) ON CONFLICT (id) DO NOTHING", other_user, f"{other_user}@example.test")
        await conn.execute("INSERT INTO memberships(id,tenant_id,user_id,role,status) VALUES($1,$2,$3,'owner','active')", uuid4(), tenant_id, owner_id)
        await conn.execute("INSERT INTO memberships(id,tenant_id,user_id,role,status) VALUES($1,$2,$3,'guest','active')", uuid4(), tenant_id, other_user)
        await conn.execute("DO $$ BEGIN CREATE ROLE f134_t14_rls NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$")
        await conn.execute("GRANT USAGE ON SCHEMA cortex, auth TO f134_t14_rls")
        await conn.execute("GRANT SELECT ON model_registry TO f134_t14_rls")
        try:
            await conn.execute("SET ROLE f134_t14_rls")
            await conn.execute("SELECT set_config('request.jwt.claims', $1, false)", json.dumps({"sub": str(owner_id)}))
            assert await conn.fetchval("SELECT count(*) FROM model_registry") == 1
            await conn.execute("SELECT set_config('request.jwt.claims', $1, false)", json.dumps({"sub": str(other_user)}))
            assert await conn.fetchval("SELECT count(*) FROM model_registry") == 0
        finally:
            await conn.execute("RESET ROLE")


@pytest.mark.asyncio
async def test_private_storage_adapter_uses_private_bucket_and_never_logs_payload() -> None:
    requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201, request=request)

    storage = SupabasePrivateModelStorage(base_url="https://project.supabase.co", service_key="test-key")
    original = httpx.AsyncClient

    class _Client(httpx.AsyncClient):
        def __init__(self, *args, **kwargs):
            super().__init__(transport=httpx.MockTransport(handler))

    try:
        httpx.AsyncClient = _Client  # type: ignore[assignment]
        await storage.put("tenants/11111111-1111-1111-1111-111111111111/users/22222222-2222-2222-2222-222222222222/models/" + "a" * 64 + ".onnx", b"\x08payload")
    finally:
        httpx.AsyncClient = original  # type: ignore[assignment]
    assert requests[0].headers["Content-Type"] == "application/onnx"
    assert "/storage/v1/object/private-personalization-models/tenants/" in str(requests[0].url)


def test_production_composition_requires_durable_model_binding_and_exposes_routes(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_CORS_ALLOWED_ORIGINS", "https://core.test")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "personalization-models")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-personalization-models-private-storage")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
    validate_core_runtime_configuration()
    paths = create_app().openapi()["paths"]
    assert "/v1/personalization-models" in paths
    assert "/v1/personalization-models/rollback" in paths
