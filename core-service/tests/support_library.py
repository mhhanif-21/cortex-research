from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from abc import ABC, abstractmethod

class LibraryFilter(BaseModel):
    category: Optional[str] = None
    tag: Optional[str] = None
    contribution_type: Optional[str] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    min_rating: Optional[int] = None
    keyword: Optional[str] = None

class ReportSummary(BaseModel):
    id: str
    tenant_id: str
    user_id: str
    paper_id: str
    title: str
    content_markdown: str
    generated_at: datetime
    categories: List[str] = []
    tags: List[str] = []
    contribution_types: List[str] = []
    rating: Optional[int] = None
    deleted_at: Optional[datetime] = None

class ReportLibraryRepository(ABC):
    """
    Interface for querying the report library and submitting ratings.
    Future note (AC-004): 
    The search() method is designed as a baseline boundary. In production, 
    this will be backed by PostgreSQL's Full-Text Search (tsvector/GIN) 
    over the title and content_markdown fields, rather than in-memory filtering.
    """
    
    @abstractmethod
    def search(self, tenant_id: str, user_id: str, filters: LibraryFilter) -> List[ReportSummary]:
        pass

    @abstractmethod
    def rate_report(self, tenant_id: str, user_id: str, report_id: str, score: int) -> None:
        pass

    @abstractmethod
    def delete_report(self, tenant_id: str, user_id: str, report_id: str) -> bool:
        """
        Soft-delete a report. Returns True if deleted (or already deleted), 
        False if not found or unauthorized.
        """
