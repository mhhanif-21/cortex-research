from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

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


class _RotatingJwksClient:
    """Test-only JWKS boundary that can publish a new kid during a test."""

    def __init__(self, keys):
        self.keys = keys
        self.requested_kids = []

    def get_signing_key_from_jwt(self, token):
        key_id = jwt.get_unverified_header(token).get("kid")
        self.requested_kids.append(key_id)
        key = self.keys.get(key_id)
        if key is None:
            raise jwt.PyJWKClientError("unknown signing key")
        return SimpleNamespace(key=key)


def _es256_token(private_key, *, key_id, issuer, **claim_overrides):
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(uuid4()),
        "aud": "authenticated",
        "iss": issuer,
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    claims.update(claim_overrides)
    return jwt.encode(
        claims,
        private_key,
        algorithm="ES256",
        headers={"kid": key_id},
    )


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


def test_production_token_verifier_accepts_es256_and_refreshes_for_new_kid():
    issuer = "https://example.supabase.co/auth/v1"
    first_key = ec.generate_private_key(ec.SECP256R1())
    second_key = ec.generate_private_key(ec.SECP256R1())
    jwks_client = _RotatingJwksClient({"key-1": first_key.public_key()})
    verifier = SupabaseTokenVerifier(
        jwks_url=f"{issuer}/.well-known/jwks.json",
        issuer=issuer,
        require_exp=True,
        jwks_client=jwks_client,
    )

    first = _es256_token(first_key, key_id="key-1", issuer=issuer)
    assert verifier.verify(first)

    jwks_client.keys["key-2"] = second_key.public_key()
    second = _es256_token(second_key, key_id="key-2", issuer=issuer)
    assert verifier.verify(second)
    assert jwks_client.requested_kids == ["key-1", "key-2"]


def test_production_token_verifier_fails_closed_for_invalid_claims_or_key():
    issuer = "https://example.supabase.co/auth/v1"
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwks_client = _RotatingJwksClient({"active": private_key.public_key()})
    verifier = SupabaseTokenVerifier(
        jwks_url=f"{issuer}/.well-known/jwks.json",
        issuer=issuer,
        require_exp=True,
        jwks_client=jwks_client,
    )

    expired = _es256_token(
        private_key,
        key_id="active",
        issuer=issuer,
        exp=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    wrong_audience = _es256_token(
        private_key,
        key_id="active",
        issuer=issuer,
        aud="other-client",
    )
    wrong_issuer = _es256_token(
        private_key,
        key_id="active",
        issuer="https://attacker.invalid/auth/v1",
    )
    unknown_key = _es256_token(private_key, key_id="unknown", issuer=issuer)

    for invalid_token in (expired, wrong_audience, wrong_issuer, unknown_key):
        with pytest.raises(InvalidTokenError):
            verifier.verify(invalid_token)


def test_production_token_verifier_rejects_algorithm_downgrade():
    issuer = "https://example.supabase.co/auth/v1"
    verifier = SupabaseTokenVerifier(
        jwks_url=f"{issuer}/.well-known/jwks.json",
        issuer=issuer,
        require_exp=True,
        jwks_client=_RotatingJwksClient({}),
    )
    downgraded = jwt.encode(
        {
            "sub": str(uuid4()),
            "aud": "authenticated",
            "iss": issuer,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        "legacy-shared-secret-at-least-32-bytes",
        algorithm="HS256",
        headers={"kid": "active"},
    )

    with pytest.raises(InvalidTokenError):
        verifier.verify(downgraded)


@pytest.mark.asyncio
async def test_production_runtime_fails_closed_without_database(monkeypatch):
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "papers")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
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
