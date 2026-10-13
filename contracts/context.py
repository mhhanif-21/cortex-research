"""
contracts/context.py
Boundary: Application Core / Shared Contracts

Provides the standard RequestContext and related primitives used 
to propagate tracking, idempotency, and actor metadata safely 
across application layers.
"""
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, field_validator
from .auth import Principal


class RequestContext(BaseModel):
    """
    Carries request-scoped metadata across application layers.
    Used for audit logging, idempotency checks, and security boundaries.
    """
    correlation_id: UUID = Field(
        ...,
        description="Unique identifier for request tracing across boundaries (OpenAPI X-Correlation-ID)."
    )
    idempotency_key: str = Field(
        ...,
        min_length=16,
        max_length=128,
        description="Key used to prevent replay of the same command (OpenAPI Idempotency-Key)."
    )
    principal: Optional[Principal] = Field(
        default=None,
        description="The authenticated actor making the request. None if anonymous."
    )
    
    # We can also store generic client mutation hints for offline sync in Sprint 7.
    client_mutation_id: Optional[str] = Field(
        default=None,
        max_length=128,
        description="Optional client-side mutation ID used for offline sync resolution."
    )
    
    @field_validator('idempotency_key')
    @classmethod
    def validate_idempotency_key(cls, v: str) -> str:
        # Pydantic's min_length/max_length handles length validation before validators.
        # We add explicit strip logic to prevent whitespace-only padding.
        """Memvalidasi panjang kunci idempotensi setelah pemangkasan spasi."""
        v_stripped = v.strip()
        if len(v_stripped) < 16 or len(v_stripped) > 128:
            raise ValueError("Idempotency key must be between 16 and 128 characters after stripping.")
        return v_stripped
