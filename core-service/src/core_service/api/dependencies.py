from typing import Awaitable, Optional
import inspect
from fastapi import Header, Request, Depends
from abc import ABC, abstractmethod
from uuid import UUID

from contracts.context import RequestContext
from contracts.auth import Principal
from core_service.middleware.errors import ApplicationError

import jwt

class InvalidTokenError(Exception):
    pass

class TokenVerifier(ABC):
    @abstractmethod
    def verify(self, token: str) -> str:
        pass

class SupabaseTokenVerifier(TokenVerifier):
    def __init__(
        self,
        jwt_secret: str,
        audience: str = "authenticated",
        issuer: Optional[str] = None,
        require_exp: bool = False,
    ):
        self.jwt_secret = jwt_secret
        self.audience = audience
        self.issuer = issuer
        self.require_exp = require_exp

    def verify(self, token: str) -> str:
        try:
            options = {"require": ["sub", "aud"]}
            if self.require_exp:
                options["require"].append("exp")
            decode_kwargs = {
                "algorithms": ["HS256"],
                "audience": self.audience,
                "options": options,
            }
            if self.issuer:
                decode_kwargs["issuer"] = self.issuer
            payload = jwt.decode(
                token,
                self.jwt_secret,
                **decode_kwargs,
            )
            subject = payload.get("sub")
            if not isinstance(subject, str) or not subject.strip():
                raise InvalidTokenError("Token subject is missing")
            return subject
        except (jwt.PyJWTError, KeyError, TypeError, ValueError) as e:
            raise InvalidTokenError(str(e))

class MembershipRepository(ABC):
    @abstractmethod
    def get_principal(
        self, user_id: str
    ) -> Optional[Principal] | Awaitable[Optional[Principal]]:
        pass

# Global instances for dependency injection
_token_verifier: Optional[TokenVerifier] = None
_membership_repo: Optional[MembershipRepository] = None

def set_auth_deps(
    verifier: Optional[TokenVerifier], repo: Optional[MembershipRepository]
) -> None:
    global _token_verifier, _membership_repo
    _token_verifier = verifier
    _membership_repo = repo


def auth_deps_configured() -> bool:
    """Return whether authentication has been explicitly bound by the runtime."""

    return _token_verifier is not None and _membership_repo is not None

async def get_request_context(
    request: Request,
    authorization: Optional[str] = Header(None),
    x_correlation_id: str = Header(...),
    idempotency_key: Optional[str] = Header(None)
) -> RequestContext:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApplicationError(
            status_code=401,
            code="unauthorized",
            message="Missing or invalid authorization header"
        )
        
    token_parts = authorization.split(" ", 1)
    if len(token_parts) != 2 or not token_parts[1].strip():
        raise ApplicationError(
            status_code=401,
            code="unauthorized",
            message="Missing or invalid authorization header",
        )
    token = token_parts[1].strip()
    
    try:
        if not _token_verifier:
            raise RuntimeError("TokenVerifier not configured")
        user_id = _token_verifier.verify(token)
    except InvalidTokenError:
        raise ApplicationError(
            status_code=401,
            code="unauthorized",
            message="Invalid token"
        )
        
    if not _membership_repo:
        raise RuntimeError("MembershipRepository not configured")
        
    principal = _membership_repo.get_principal(user_id)
    if inspect.isawaitable(principal):
        principal = await principal
    
    if not idempotency_key:
        import uuid
        idempotency_key = f"read-only-{uuid.uuid4()}"
        
    try:
        correlation_id = UUID(x_correlation_id)
    except (TypeError, ValueError) as exc:
        raise ApplicationError(
            status_code=422,
            code="validation_error",
            message="X-Correlation-ID must be a valid UUID",
        ) from exc

    return RequestContext(
        correlation_id=correlation_id,
        idempotency_key=idempotency_key,
        principal=principal
    )
