import pytest
from datetime import datetime, timezone
from tests.support_library import ReportSummary, LibraryFilter
from tests.support_fakes import MockReportLibraryRepository
from tests.support_library_service import LibraryService, InvalidRatingError

def test_tc001_empty_library():
    repo = MockReportLibraryRepository()
    svc = LibraryService(repo)
    
    results = svc.search_library("t1", "u1", LibraryFilter())
    assert len(results) == 0

def test_tc002_combined_filter():
    repo = MockReportLibraryRepository()
    svc = LibraryService(repo)
    
    dt = datetime(2024, 1, 10, tzinfo=timezone.utc)
    repo.save(ReportSummary(
        id="r1", tenant_id="t1", user_id="u1", paper_id="p1", 
        title="AI alignment", content_markdown="...", generated_at=dt,
        categories=["AI"], tags=["security"]
    ))
    
    repo.save(ReportSummary(
        id="r2", tenant_id="t1", user_id="u1", paper_id="p2", 
        title="AI models", content_markdown="...", generated_at=dt,
        categories=["AI"]
    ))
    
    # Combined filter: category AI and tag security
    f = LibraryFilter(category="AI", tag="security")
    results = svc.search_library("t1", "u1", f)
    
    assert len(results) == 1
    assert results[0].id == "r1"

def test_tc003_keyword_filter():
    repo = MockReportLibraryRepository()
    svc = LibraryService(repo)
    
    dt = datetime(2024, 1, 10, tzinfo=timezone.utc)
    repo.save(ReportSummary(
        id="r1", tenant_id="t1", user_id="u1", paper_id="p1", 
        title="Quantum mechanics basics", content_markdown="detailed physics explanation", generated_at=dt,
    ))
    
    # Keyword matches content
    f1 = LibraryFilter(keyword="physics")
    assert len(svc.search_library("t1", "u1", f1)) == 1
    
    # Keyword matches title
    f2 = LibraryFilter(keyword="QUANTUM")
    assert len(svc.search_library("t1", "u1", f2)) == 1
    
    # Keyword no match
    f3 = LibraryFilter(keyword="biology")
    assert len(svc.search_library("t1", "u1", f3)) == 0

def test_tc004_invalid_rating_rejected():
    repo = MockReportLibraryRepository()
    svc = LibraryService(repo)
    
    dt = datetime(2024, 1, 10, tzinfo=timezone.utc)
    repo.save(ReportSummary(
        id="r1", tenant_id="t1", user_id="u1", paper_id="p1", 
        title="T1", content_markdown="...", generated_at=dt,
    ))
    
    with pytest.raises(InvalidRatingError):
        svc.rate_report("t1", "u1", "r1", 0)
        
    with pytest.raises(InvalidRatingError):
        svc.rate_report("t1", "u1", "r1", 11)
        
    svc.rate_report("t1", "u1", "r1", 8)
    
    # Check rating applied
    results = svc.search_library("t1", "u1", LibraryFilter(min_rating=8))
    assert len(results) == 1
    assert results[0].rating == 8
