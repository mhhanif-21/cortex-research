from typing import Optional
from datetime import datetime
from pydantic import BaseModel

class Job(BaseModel):
    job_id: str
    job_type: str
    status: str
    attempt_count: Optional[int] = None
    error_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime
