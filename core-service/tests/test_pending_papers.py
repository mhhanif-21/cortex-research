import pytest
from core_service.domain.paper import Paper, PaperStatus
from core_service.domain.paper_repository import MockPaperRepository
from core_service.domain.pending_service import PendingPaperService

def create_paper(id: str, status: PaperStatus) -> Paper:
    return Paper(
        id=id,
        tenant_id="t1",
        user_id="u1",
        arxiv_id=f"arxiv:{id}",
        status=status,
        version=1
    )

def test_tc001_empty_pending_list():
    repo = MockPaperRepository()
    # Insert papers that are NOT deferred
    repo.save(create_paper("p1", PaperStatus.ACCEPTED))
    repo.save(create_paper("p2", PaperStatus.REJECTED))
    
    svc = PendingPaperService(repo=repo)
    pending = svc.list_pending_papers("t1", "u1")
    
    assert len(pending) == 0

def test_tc002_pending_sorted_newest_first():
    repo = MockPaperRepository()
    repo.save(create_paper("p1", PaperStatus.DEFERRED))
    repo.save(create_paper("p2", PaperStatus.DEFERRED))
    
    svc = PendingPaperService(repo=repo)
    pending = svc.list_pending_papers("t1", "u1")
    
    assert len(pending) == 2
    # p2 was saved last, should be first
    assert pending[0].id == "p2"
    assert pending[1].id == "p1"

def test_tc003_non_deferred_cannot_trigger_report():
    repo = MockPaperRepository()
    repo.save(create_paper("p1", PaperStatus.ACCEPTED))
    
    svc = PendingPaperService(repo=repo)
    with pytest.raises(ValueError, match="Only deferred papers can be selected"):
        svc.select_for_report("t1", "u1", "p1")

def test_select_deferred_for_report():
    repo = MockPaperRepository()
    repo.save(create_paper("p1", PaperStatus.DEFERRED))
    
    svc = PendingPaperService(repo=repo)
    job = svc.select_for_report("t1", "u1", "p1")
    
    assert job.job_id == "job-p1"
    assert job.status == "accepted"
    
    paper = repo.get_paper("t1", "p1")
    assert paper.status == PaperStatus.PROCESSING
