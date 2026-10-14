"""API and PostgreSQL evidence for owner model-route configuration."""

from __future__ import annotations

import os
from uuid import uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

from contracts.api.v1.model_routes import (
    GEMINI_MODEL_IDS,
    MODEL_ROUTE_KEYS,
    ModelRoute,
    ModelRoutePatch,
)
from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from core_service.api.dependencies import MembershipRepository, TokenVerifier, set_auth_deps
from core_service.app import create_app
from core_service.infrastructure.model_route_runtime import (
    AsyncpgModelRouteRepository,
    ModelRouteConflictError,
    set_model_route_repo,
)
from core_service.infrastructure.supabase_runtime import validate_core_runtime_configuration


TENANT_ID = "11111111-1111-1111-1111-111111111111"
OWNER_ID = "22222222-2222-2222-2222-222222222222"


class _Verifier(TokenVerifier):
    def verify(self, token: str) -> str:
        return OWNER_ID if token == "owner" else "33333333-3333-3333-3333-333333333333"


class _Memberships(MembershipRepository):
    def get_principal(self, user_id: str) -> Principal:
        role = Role.OWNER if user_id == OWNER_ID else Role.GUEST
        return Principal(
            user_id=user_id,
            scopes=[TenantScope(tenant_id=TENANT_ID, role=role, status=MembershipStatus.ACTIVE)],
        )


class _InactiveMemberships(MembershipRepository):
    def get_principal(self, user_id: str) -> Principal:
        return Principal(
            user_id=user_id,
            scopes=[TenantScope(tenant_id=TENANT_ID, role=Role.OWNER, status=MembershipStatus.REVOKED)],
        )


class _ApiRoutes:
    async def get_routes(self, tenant_id: str, user_id: str):
        assert (tenant_id, user_id) == (TENANT_ID, OWNER_ID)
        return tuple(ModelRoute(route_key=key, model_order=GEMINI_MODEL_IDS) for key in MODEL_ROUTE_KEYS)

    async def patch_route(self, tenant_id: str, user_id: str, route_key: str, patch: ModelRoutePatch):
        assert (tenant_id, user_id, route_key, patch.expected_version) == (TENANT_ID, OWNER_ID, "report.write", 1)
        return ModelRoute(route_key=route_key, model_order=patch.model_order, version=2)


@pytest.fixture
def api_client():
    set_auth_deps(_Verifier(), _Memberships())
    set_model_route_repo(_ApiRoutes())
    try:
        yield TestClient(create_app())
    finally:
        set_auth_deps(None, None)
        set_model_route_repo(None)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Correlation-ID": str(uuid4())}


def test_owner_api_returns_all_routes_and_reorders_one_route(api_client: TestClient) -> None:
    response = api_client.get("/v1/model-routes", headers=_headers("owner"))
    assert response.status_code == 200
    assert {route["route_key"] for route in response.json()["routes"]} == set(MODEL_ROUTE_KEYS)

    patched = api_client.patch(
        "/v1/model-routes/report.write",
        headers=_headers("owner"),
        json={"expected_version": 1, "model_order": list(reversed(GEMINI_MODEL_IDS))},
    )
    assert patched.status_code == 200
    assert patched.json()["version"] == 2
    assert patched.json()["model_order"] == list(reversed(GEMINI_MODEL_IDS))


def test_model_route_api_rejects_guest_and_invalid_route_order(api_client: TestClient) -> None:
    assert api_client.get("/v1/model-routes", headers=_headers("guest")).status_code == 403
    response = api_client.patch(
        "/v1/model-routes/report.write",
        headers=_headers("owner"),
        json={"expected_version": 1, "model_order": [GEMINI_MODEL_IDS[0]] * 4},
    )
    assert response.status_code == 422


def test_model_route_api_rejects_inactive_owner_membership() -> None:
    set_auth_deps(_Verifier(), _InactiveMemberships())
    set_model_route_repo(_ApiRoutes())
    try:
        assert TestClient(create_app()).get("/v1/model-routes", headers=_headers("owner")).status_code == 403
    finally:
        set_auth_deps(None, None)
        set_model_route_repo(None)


@pytest_asyncio.fixture
async def pool():
    database_pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await database_pool.execute("TRUNCATE model_routes, llm_call_log, quota_usage_log CASCADE")
        yield database_pool
    finally:
        await database_pool.close()


async def _seed_routes(pool, tenant, user) -> None:
    await pool.executemany(
        "INSERT INTO model_routes(id,tenant_id,user_id,route_key,models) VALUES($1,$2,$3,$4,$5::jsonb)",
        [(uuid4(), tenant, user, key, '["gemini-3.5-flash-lite","gemini-3.5-flash","gemini-3.6-flash","gemini-3.7-flash"]') for key in MODEL_ROUTE_KEYS],
    )


@pytest.mark.asyncio
async def test_postgresql_routes_are_scoped_complete_and_compare_and_swap(pool) -> None:
    tenant, owner, other = uuid4(), uuid4(), uuid4()
    await _seed_routes(pool, tenant, owner)
    await _seed_routes(pool, tenant, other)
    repository = AsyncpgModelRouteRepository(pool)

    routes = await repository.get_routes(str(tenant), str(owner))
    assert len(routes) == 12
    changed = await repository.patch_route(
        str(tenant), str(owner), "report.write",
        ModelRoutePatch(expected_version=1, model_order=tuple(reversed(GEMINI_MODEL_IDS))),
    )
    assert changed.version == 2
    assert changed.model_order == tuple(reversed(GEMINI_MODEL_IDS))
    with pytest.raises(ModelRouteConflictError):
        await repository.patch_route(
            str(tenant), str(owner), "report.write",
            ModelRoutePatch(expected_version=1, model_order=GEMINI_MODEL_IDS),
        )
    assert (await repository.get_routes(str(tenant), str(other)))[8].version == 1


def test_production_model_route_composition_requires_the_durable_binding(monkeypatch) -> None:
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_CORS_ALLOWED_ORIGINS", "https://core.test")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "model-routes")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "inmemory-model-routes")
    with pytest.raises(RuntimeError, match="mock/fake/in-memory"):
        validate_core_runtime_configuration()

    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-model-routes")
    validate_core_runtime_configuration()
    paths = create_app().openapi()["paths"]
    assert "/v1/model-routes" in paths
