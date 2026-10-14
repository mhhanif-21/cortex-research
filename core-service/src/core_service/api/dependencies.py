"""Dependency FastAPI bersama untuk autentikasi dan scope tenant."""

from typing import Any, Awaitable, Optional
import inspect
from fastapi import Header, Request, Depends
from abc import ABC, abstractmethod
from uuid import UUID

from contracts.context import RequestContext
from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from contracts.errors import ErrorCode
from core_service.middleware.errors import ApplicationError
from core_service.infrastructure.runtime_bindings import (
    get_runtime_binding,
    runtime_binding_configured,
    set_runtime_binding,
)

import jwt

class InvalidTokenError(Exception):
    """Kesalahan token akses tidak valid atau gagal diverifikasi."""

class TokenVerifier(ABC):
    """Port verifikasi token akses menjadi subject pengguna."""

    @abstractmethod
    def verify(self, token: str) -> str:
        """Memvalidasi token dan mengembalikan subject pengguna terverifikasi."""

class SupabaseTokenVerifier(TokenVerifier):
    """Verify Supabase access tokens with one explicitly selected algorithm.

    Production uses the project's HTTPS JWKS endpoint and accepts ES256 only.
    A symmetric secret remains available for local/test runtimes that still
    issue legacy HS256 fixtures.  The two modes are mutually exclusive so an
    attacker cannot downgrade an asymmetric token to a shared-secret path.
    """

    def __init__(
        self,
        jwt_secret: Optional[str] = None,
        jwks_url: Optional[str] = None,
        audience: str = "authenticated",
        issuer: Optional[str] = None,
        require_exp: bool = False,
        jwks_client: Optional[Any] = None,
    ):
        has_secret = bool(jwt_secret and jwt_secret.strip())
        has_jwks = bool(jwks_url and jwks_url.strip())
        if has_secret == has_jwks:
            raise ValueError("exactly one JWT verification source must be configured")
        if jwks_client is not None and not has_jwks:
            raise ValueError("jwks_client requires jwks_url")

        self.jwt_secret = jwt_secret.strip() if has_secret and jwt_secret else None
        self.jwks_url = jwks_url.strip() if has_jwks and jwks_url else None
        self.algorithm = "HS256" if self.jwt_secret is not None else "ES256"
        self._jwks_client = (
            jwks_client
            if jwks_client is not None
            else jwt.PyJWKClient(self.jwks_url, cache_keys=True, timeout=5)
            if self.jwks_url is not None
            else None
        )
        self.audience = audience
        self.issuer = issuer
        self.require_exp = require_exp

    def verify(self, token: str) -> str:
        """Memverifikasi token JWT dan mengembalikan identitas subjeknya."""
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != self.algorithm:
                raise InvalidTokenError("Token algorithm is not allowed")

            verification_key: Any = self.jwt_secret
            if self._jwks_client is not None:
                key_id = header.get("kid")
                if not isinstance(key_id, str) or not key_id.strip():
                    raise InvalidTokenError("Token key identifier is missing")
                # PyJWKClient caches the key set and refreshes it when a new kid
                # appears, allowing Supabase signing-key rotation to converge.
                verification_key = self._jwks_client.get_signing_key_from_jwt(token).key

            options = {"require": ["sub", "aud"]}
            if self.require_exp:
                options["require"].append("exp")
            decode_kwargs = {
                "algorithms": [self.algorithm],
                "audience": self.audience,
                "options": options,
            }
            if self.issuer:
                decode_kwargs["issuer"] = self.issuer
            payload = jwt.decode(
                token,
                verification_key,
                **decode_kwargs,
            )
            subject = payload.get("sub")
            if not isinstance(subject, str) or not subject.strip():
                raise InvalidTokenError("Token subject is missing")
            return subject
        except InvalidTokenError:
            raise
        except (jwt.PyJWTError, KeyError, OSError, TypeError, ValueError) as e:
            raise InvalidTokenError(str(e))

class MembershipRepository(ABC):
    """Port pembacaan principal dan keanggotaan tenant pengguna."""

    @abstractmethod
    def get_principal(
        self, user_id: str
    ) -> Optional[Principal] | Awaitable[Optional[Principal]]:
        """Mengembalikan principal pengguna bila keanggotaannya ditemukan."""

# Global instances for dependency injection
_token_verifier: Optional[TokenVerifier] = None
_membership_repo: Optional[MembershipRepository] = None

def set_auth_deps(
    verifier: Optional[TokenVerifier], repo: Optional[MembershipRepository]
) -> None:
    """Mengikat verifier dan membership ke runtime aplikasi atau DI lokal."""

    global _token_verifier, _membership_repo
    captured = set_runtime_binding("token_verifier", verifier)
    set_runtime_binding("membership_repo", repo)
    if captured:
        return
    _token_verifier = verifier
    _membership_repo = repo


def auth_deps_configured() -> bool:
    """Return whether authentication has been explicitly bound by the runtime."""

    return runtime_binding_configured("token_verifier", _token_verifier) and runtime_binding_configured(
        "membership_repo", _membership_repo
    )

async def get_request_context(
    request: Request,
    authorization: Optional[str] = Header(None),
    x_correlation_id: Optional[str] = Header(None),
    idempotency_key: Optional[str] = Header(None)
) -> RequestContext:
    """Membangun RequestContext terautentikasi dari header bearer dan correlation id."""

    if not authorization or not authorization.startswith("Bearer "):
        raise ApplicationError(
            status_code=401,
            code=ErrorCode.UNAUTHORIZED,
            message="Missing or invalid authorization header"
        )
        
    token_parts = authorization.split(" ", 1)
    if len(token_parts) != 2 or not token_parts[1].strip():
        raise ApplicationError(
            status_code=401,
            code=ErrorCode.UNAUTHORIZED,
            message="Missing or invalid authorization header",
        )
    token = token_parts[1].strip()
    
    try:
        token_verifier = get_runtime_binding("token_verifier", _token_verifier)
        if not token_verifier:
            raise RuntimeError("TokenVerifier not configured")
        user_id = token_verifier.verify(token)
    except InvalidTokenError:
        raise ApplicationError(
            status_code=401,
            code=ErrorCode.UNAUTHORIZED,
            message="Invalid token"
        )
        
    membership_repo = get_runtime_binding("membership_repo", _membership_repo)
    if not membership_repo:
        raise RuntimeError("MembershipRepository not configured")
        
    principal = membership_repo.get_principal(user_id)
    if inspect.isawaitable(principal):
        principal = await principal
    
    if not idempotency_key:
        import uuid
        idempotency_key = f"read-only-{uuid.uuid4()}"
        
    if not x_correlation_id:
        import uuid
        correlation_id = uuid.uuid4()
    else:
        try:
            correlation_id = UUID(x_correlation_id)
        except (TypeError, ValueError) as exc:
            raise ApplicationError(
                status_code=422,
                code=ErrorCode.VALIDATION_ERROR,
                message="X-Correlation-ID must be a valid UUID",
            ) from exc

    return RequestContext(
        correlation_id=correlation_id,
        idempotency_key=idempotency_key,
        principal=principal
    )


def resolve_active_tenant_scope(principal: Optional[Principal]) -> TenantScope:
    """Mengembalikan scope tenant aktif pertama dari principal terverifikasi."""

    if principal is None:
        raise ApplicationError(
            status_code=401,
            code=ErrorCode.UNAUTHORIZED,
            message="Authentication required",
        )
    for scope in principal.scopes:
        if scope.status == MembershipStatus.ACTIVE:
            return scope
    raise ApplicationError(
        status_code=403,
        code=ErrorCode.FORBIDDEN,
        message="No active tenant scope",
    )


async def require_active_tenant(
    ctx: RequestContext = Depends(get_request_context),
) -> TenantScope:
    """Dependency tunggal yang menjamin keanggotaan tenant aktif untuk seluruh router."""

    return resolve_active_tenant_scope(ctx.principal)


def require_owner_role(scope: TenantScope) -> None:
    """Menolak akses kecuali scope tenant aktif berperan owner."""

    if not scope.role.satisfies(Role.OWNER):
        raise ApplicationError(
            status_code=403,
            code=ErrorCode.FORBIDDEN,
            message="Owner access is required",
        )


async def require_owner_tenant(
    scope: TenantScope = Depends(require_active_tenant),
) -> TenantScope:
    """Dependency turunan require_active_tenant yang mewajibkan peran owner."""

    require_owner_role(scope)
    return scope
