from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest

from contracts.auth import MembershipStatus, Role
from core_service.api.dependencies import InvalidTokenError, SupabaseTokenVerifier
from core_service.infrastructure.supabase_runtime import (
    AsyncpgMembershipRepository,
    RuntimeConfigurationError,
    configure_core_runtime_from_environment,
)


class _FakePool:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    async def fetch(self, query, *args):
        self.calls.append((query, args))
        return self.rows


@pytest.mark.asyncio
async def test_membership_repository_returns_only_active_server_scopes():
    user_id = uuid4()
    tenant_id = uuid4()
    pool = _FakePool(
        [{"tenant_id": tenant_id, "role": "owner", "status": "active"}]
    )

    principal = await AsyncpgMembershipRepository(pool).get_principal(str(user_id))

    assert principal is not None
    assert principal.user_id == str(user_id)
    assert principal.scopes[0].tenant_id == str(tenant_id)
    assert principal.scopes[0].role == Role.OWNER
    assert principal.scopes[0].status == MembershipStatus.ACTIVE
    assert "status = 'active'" in pool.calls[0][0]


@pytest.mark.asyncio
async def test_membership_repository_fails_closed_for_non_uuid_subject():
    pool = _FakePool([])

    assert await AsyncpgMembershipRepository(pool).get_principal("not-a-uuid") is None
    assert pool.calls == []


def test_production_token_verifier_requires_expiry_and_optional_issuer():
    secret = "runtime-test-secret"
    issuer = "https://example.supabase.co/auth/v1"
    verifier = SupabaseTokenVerifier(
        jwt_secret=secret,
        issuer=issuer,
        require_exp=True,
    )
    now = datetime.now(timezone.utc)
    valid = jwt.encode(
        {
            "sub": str(uuid4()),
            "aud": "authenticated",
            "iss": issuer,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        secret,
        algorithm="HS256",
    )

    assert verifier.verify(valid)

    without_exp = jwt.encode(
        {"sub": str(uuid4()), "aud": "authenticated", "iss": issuer},
        secret,
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        verifier.verify(without_exp)


@pytest.mark.asyncio
async def test_production_runtime_fails_closed_without_database(monkeypatch):
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(RuntimeConfigurationError, match="DATABASE_URL"):
        await configure_core_runtime_from_environment()


@pytest.mark.asyncio
async def test_database_runtime_fails_closed_without_jwt_secret(monkeypatch):
    monkeypatch.setenv("CORE_RUNTIME_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", "postgresql://local-only")
    monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)

    with pytest.raises(RuntimeConfigurationError, match="SUPABASE_JWT_SECRET"):
        await configure_core_runtime_from_environment()
