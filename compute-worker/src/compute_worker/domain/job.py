import enum
from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
import uuid

class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    RETRYABLE = "retryable"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

class JobOutcome(str, enum.Enum):
    """
    Outcome dari satu eksekusi job yang dikembalikan oleh JobHandler.

    SUCCEEDED  : Job selesai dengan sukses. job_queue update ke 'succeeded'.
    RETRYABLE  : Kegagalan sementara — job akan di-retry sesuai policy
                 (4 jam kemudian, max 3x/hari per IC-JOB-001, FR-GEN-010/011).
    FAILED     : Kegagalan terminal — job tidak akan di-retry otomatis.
    """
    SUCCEEDED = "succeeded"
    RETRYABLE = "retryable"
    FAILED = "failed"

class Job(BaseModel):
    """
    Represents a durable queue job for the Worker.
    Mapped to job_queue physical schema.
    """
    id: uuid.UUID = Field(alias="job_id")
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    type: str = Field(alias="job_type")
    business_key: Optional[str] = None
    idempotency_key: Optional[str] = None
    payload_ref: Optional[str] = None
    contract_version: Optional[str] = None
    status: JobStatus
    priority: int = 0
    attempt_count: int = 0
    next_attempt_at: Optional[datetime] = None
    lease_owner: Optional[str] = None
    lease_expires_at: Optional[datetime] = None
    heartbeat_at: Optional[datetime] = None
    correlation_id: Optional[uuid.UUID] = None
    error_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    version: int = 1

    model_config = ConfigDict(populate_by_name=True)

    def is_claimable(self, now: datetime) -> bool:
        """Check if job can be claimed based on status and schedule."""
        if self.status not in (JobStatus.QUEUED, JobStatus.RETRYABLE):
            return False
        if self.next_attempt_at and self.next_attempt_at > now:
            return False
        return True
