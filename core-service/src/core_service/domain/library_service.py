from typing import List
from core_service.domain.library import LibraryFilter, ReportSummary, ReportLibraryRepository

class InvalidRatingError(ValueError):
    pass

class LibraryService:
    def __init__(self, repo: ReportLibraryRepository):
        self.repo = repo

    def search_library(self, tenant_id: str, user_id: str, filters: LibraryFilter) -> List[ReportSummary]:
        return self.repo.search(tenant_id, user_id, filters)

    def rate_report(self, tenant_id: str, user_id: str, report_id: str, score: int) -> None:
        if not (1 <= score <= 10):
            raise InvalidRatingError("Rating score must be between 1 and 10.")
        self.repo.rate_report(tenant_id, user_id, report_id, score)

    def delete_report(self, tenant_id: str, user_id: str, report_id: str) -> None:
        if not self.repo.delete_report(tenant_id, user_id, report_id):
            raise ValueError(f"Report {report_id} not found or unauthorized.")
