from typing import Optional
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
    def __init__(self, jwt_secret: str, audience: str = "authenticated"):
        self.jwt_secret = jwt_secret
        self.audience = audience

    def verify(self, token: str) -> str:
        try:
            payload = jwt.decode(
                token, 
                self.jwt_secret, 
                algorithms=["HS256"], 
                audience=self.audience
            )
            return payload["sub"]
        except jwt.PyJWTError as e:
            raise InvalidTokenError(str(e))

class MembershipRepository(ABC):
    @abstractmethod
    def get_principal(self, user_id: str) -> Optional[Principal]:
        pass

# Global instances for dependency injection
_token_verifier: Optional[TokenVerifier] = None
_membership_repo: Optional[MembershipRepository] = None

def set_auth_deps(verifier: TokenVerifier, repo: MembershipRepository):
    global _token_verifier, _membership_repo
    _token_verifier = verifier
    _membership_repo = repo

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
        
    token = authorization.split(" ")[1]
    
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
    
    if not idempotency_key:
        import uuid
        idempotency_key = f"read-only-{uuid.uuid4()}"
        
    return RequestContext(
        correlation_id=UUID(x_correlation_id),
        idempotency_key=idempotency_key,
        principal=principal
    )
