from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime, timezone
import uuid

class AuditEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str
    entity_type: str
    entity_id: Optional[str] = None
    reason: Optional[str] = None
    correlation_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    actor_id: Optional[str] = None
    tenant_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

class AuditRepository(ABC):
    @abstractmethod
    def save(self, event: AuditEvent) -> None:
        pass

class MockAuditRepository(AuditRepository):
    def __init__(self):
        self.events = []
        
    def save(self, event: AuditEvent) -> None:
        self.events.append(event)

class AuditWriter:
    """
    Service to write audit logs. 
    It ensures PII, secrets, and prompts are redacted for privacy and security.
    """
    
    # Fields that should be redacted
    SENSITIVE_KEYS = {"token", "api_key", "password", "prompt", "secret", "authorization"}
    
    def __init__(self, repository: AuditRepository):
        self.repository = repository
        
    def _redact_metadata(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        redacted = {}
        for k, v in metadata.items():
            if any(sensitive in k.lower() for sensitive in self.SENSITIVE_KEYS):
                redacted[k] = "***REDACTED***"
            elif isinstance(v, dict):
                redacted[k] = self._redact_metadata(v)
            else:
                redacted[k] = v
        return redacted

    def write_event(
        self, 
        correlation_id: str,
        event_type: str, 
        entity_type: str,
        entity_id: Optional[str] = None,
        reason: Optional[str] = None,
        actor_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        if not correlation_id:
            raise ValueError("correlation_id is required for audit events")
            
        safe_metadata = self._redact_metadata(metadata or {})
        
        event = AuditEvent(
            correlation_id=correlation_id,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            reason=reason,
            actor_id=actor_id,
            tenant_id=tenant_id,
            metadata=safe_metadata
        )
        self.repository.save(event)

# Global injection shell
_audit_writer: Optional[AuditWriter] = None

def get_audit_writer() -> AuditWriter:
    global _audit_writer
    if not _audit_writer:
        _audit_writer = AuditWriter(MockAuditRepository())
    return _audit_writer

def set_audit_writer(writer: Optional[AuditWriter]):
    global _audit_writer
    _audit_writer = writer
