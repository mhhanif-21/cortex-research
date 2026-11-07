"""Skema kontrak paper, triage, dan daftar harian."""

from typing import Optional, List, Literal
from datetime import datetime, date
from pydantic import BaseModel, Field

class Paper(BaseModel):
    """Representasi publik sebuah paper beserta metadata utamanya."""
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
    triage_state: Optional[str] = None
    version: int
    updated_at: Optional[datetime] = None
    active_job_id: Optional[str] = None
    report_id: Optional[str] = None
    next_attempt_at: Optional[datetime] = None
    pipeline_version: Optional[str] = None
    format_label: Optional[str] = None
    job_status: Optional[str] = None
    failure_code: Optional[str] = None
    decision: Literal["undecided", "selected", "rejected", "skipped"] = "undecided"
    decision_actor: Literal["user", "llm", "unknown"] = "unknown"
    decided_at: Optional[datetime] = None
    report_status: Optional[str] = None
    category_name: Optional[str] = None

class PaperPage(BaseModel):
    """Halaman hasil paginasi daftar paper beserta kursor berikutnya."""
    items: List[Paper]

    next_cursor: Optional[str] = None

class DailyList(BaseModel):
    """Daftar paper harian beserta tanggal lokal dan statusnya."""
    id: str
    local_date: date
    status: str
    items: List[Paper]
    available_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    finalized_at: Optional[datetime] = None
    finalized_by: Optional[Literal["user", "llm"]] = None
    can_select: bool = False

class TriageRequest(BaseModel):
    """Permintaan triage paper beserta aksi dan skor minatnya."""
    action: Literal["accept", "reject", "defer"]
    interest_score: Optional[int] = Field(None, ge=1, le=10)
    score_source: Optional[str] = None
    client_mutation_id: Optional[str] = None
    base_version: Optional[int] = Field(None, ge=1)

class TriageResult(BaseModel):
    """Hasil triage paper beserta versi dan token undo."""
    paper_id: str
    action: str
    interest_score: Optional[int] = None
    score_source: Optional[str] = None
    version: int
    undo_token: Optional[str] = None

class TriageUndoRequest(BaseModel):
    """Permintaan pembatalan triage dengan token undo."""
    undo_token: str = Field(min_length=16, max_length=1024)

class AuditEntry(BaseModel):
    """Catatan audit tunggal beserta entitas dan alasannya."""
    id: str
    event_type: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    reason: Optional[str] = None
    metadata: dict = Field(default_factory=dict)
    created_at: datetime
