"""Skema kontrak status pekerjaan asinkron."""

from typing import Optional
from datetime import datetime
from pydantic import BaseModel

class Job(BaseModel):
    """Representasi publik job beserta status dan alasan kesalahannya."""
    job_id: str
    job_type: str
    status: str
    attempt_count: Optional[int] = None
    error_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime
