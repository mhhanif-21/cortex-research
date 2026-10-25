"""Skema dan pembangun amplop kesalahan standar."""
from typing import Dict, Any, Optional
from uuid import UUID
from pydantic import Field
from contracts.validation import ContractBaseModel
from contracts.redaction import redact_sensitive_fields

class ErrorDetail(ContractBaseModel):
    """Detail kesalahan tunggal beserta kode, pesan, dan correlation id."""
    code: str
    message: str
    correlation_id: UUID = Field(
        ...,
        description="Mandatory for distributed tracing and cross-service debugging. Client support tickets must include this ID for log correlation."
    )
    details: Dict[str, Any] = Field(default_factory=dict)

class ErrorEnvelope(ContractBaseModel):
    """Amplop respons kesalahan standar API."""
    error: ErrorDetail


def build_error_envelope(
    code: str, 
    message: str, 
    correlation_id: UUID | str, 
    details: Optional[Dict[str, Any]] = None
) -> ErrorEnvelope:
    """Membangun amplop kesalahan dengan detail yang disensor secara rekursif."""
    safe_details = redact_sensitive_fields(details or {})
                
    return ErrorEnvelope(
        error=ErrorDetail(
            code=code,
            message=message,
            correlation_id=correlation_id,
            details=safe_details
        )
    )
