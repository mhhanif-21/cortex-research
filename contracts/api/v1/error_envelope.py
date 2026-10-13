"""Skema dan pembangun amplop kesalahan standar."""
from typing import Dict, Any, Optional
from uuid import UUID
from pydantic import Field
from contracts.validation import ContractBaseModel

# Keys that must be redacted from error details to prevent information disclosure (SA-004)
SENSITIVE_KEYS = {"token", "password", "api_key", "prompt", "secret", "personal_payload"}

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
    """
    Builds a standard ErrorEnvelope.
    Automatically redacts sensitive keys from the details dictionary.
    """
    safe_details = {}
    if details:
        for k, v in details.items():
            if any(sensitive in k.lower() for sensitive in SENSITIVE_KEYS):
                safe_details[k] = "***REDACTED***"
            else:
                safe_details[k] = v
                
    return ErrorEnvelope(
        error=ErrorDetail(
            code=code,
            message=message,
            correlation_id=correlation_id,
            details=safe_details
        )
    )
