from typing import Optional, List, Literal
from datetime import datetime, date
from pydantic import BaseModel, Field

class Paper(BaseModel):
    id: str
    arxiv_id: str
    source_revision: str
    title: str
    authors: List[str] = Field(default_factory=list)
    abstract_en: str
    abstract_id: Optional[str] = None
    translation_status: Optional[str] = None
    published_at: datetime
    status: str
    version: int
    updated_at: Optional[datetime] = None
    active_job_id: Optional[str] = None
    report_id: Optional[str] = None
    next_attempt_at: Optional[datetime] = None

class PaperPage(BaseModel):
    items: List[Paper]
    next_cursor: Optional[str] = None

class DailyList(BaseModel):
    id: str
    local_date: date
    status: str
    items: List[Paper]

class TriageRequest(BaseModel):
    action: Literal["accept", "reject", "defer"]
    interest_score: Optional[int] = Field(None, ge=1, le=10)
    score_source: Optional[str] = None
    client_mutation_id: Optional[str] = None
    base_version: Optional[int] = Field(None, ge=1)

class TriageResult(BaseModel):
    paper_id: str
    action: str
    interest_score: Optional[int] = None
    score_source: Optional[str] = None
    version: int
    undo_token: Optional[str] = None

class TriageUndoRequest(BaseModel):
    undo_token: str = Field(min_length=16, max_length=1024)

class AuditEntry(BaseModel):
    id: str
    event_type: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    reason: Optional[str] = None
    metadata: dict = Field(default_factory=dict)
    created_at: datetime
