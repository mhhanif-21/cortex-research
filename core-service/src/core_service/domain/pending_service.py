from typing import List, Optional
from core_service.domain.paper import Paper, PaperStatus
from core_service.domain.paper_repository import PaperRepository, get_paper_repo

class JobPlaceholder:
    def __init__(self, job_id: str, status: str):
        self.job_id = job_id
        self.status = status

class PendingPaperService:
    def __init__(self, repo: Optional[PaperRepository] = None):
        self.repo = repo or get_paper_repo()

    def list_pending_papers(self, tenant_id: str, user_id: str) -> List[Paper]:
        return self.repo.get_pending_papers(tenant_id, user_id)

    def select_for_report(self, tenant_id: str, user_id: str, paper_id: str) -> JobPlaceholder:
        paper = self.repo.get_paper(tenant_id, paper_id)
        if not paper:
            raise ValueError("Paper not found")
        
        if paper.status != PaperStatus.DEFERRED:
            raise ValueError("Only deferred papers can be selected for report")
        
        # Transition to processing
        paper.mark_processing()
        self.repo.save(paper)
        
        return JobPlaceholder(job_id=f"job-{paper_id}", status="accepted")
