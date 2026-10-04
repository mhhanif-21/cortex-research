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
        pass

class MockReportLibraryRepository(ReportLibraryRepository):
    def __init__(self):
        self.reports = {}

    def save(self, report: ReportSummary):
        self.reports[report.id] = report

    def search(self, tenant_id: str, user_id: str, filters: LibraryFilter) -> List[ReportSummary]:
        results = []
        for report in self.reports.values():
            if report.tenant_id != tenant_id or report.user_id != user_id:
                continue
            if report.deleted_at is not None:
                continue
                
            if filters.category and filters.category not in report.categories:
                continue
            if filters.tag and filters.tag not in report.tags:
                continue
            if filters.contribution_type and filters.contribution_type not in report.contribution_types:
                continue
            if filters.date_from and report.generated_at < filters.date_from:
                continue
            if filters.date_to and report.generated_at > filters.date_to:
                continue
            if filters.min_rating is not None and (report.rating is None or report.rating < filters.min_rating):
                continue
                
            if filters.keyword:
                kw = filters.keyword.lower()
                if kw not in report.title.lower() and kw not in report.content_markdown.lower():
                    continue
            
            results.append(report)
            
        return results

    def rate_report(self, tenant_id: str, user_id: str, report_id: str, score: int) -> None:
        if report_id in self.reports:
            r = self.reports[report_id]
            if r.tenant_id == tenant_id and r.user_id == user_id and r.deleted_at is None:
                r.rating = score

    def delete_report(self, tenant_id: str, user_id: str, report_id: str) -> bool:
        if report_id in self.reports:
            r = self.reports[report_id]
            if r.tenant_id == tenant_id and r.user_id == user_id:
                if r.deleted_at is None:
                    r.deleted_at = datetime.now()
                return True
        return False
