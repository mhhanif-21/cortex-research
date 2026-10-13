import pytest
from core_service.domain.paper import Paper, PaperStatus
from tests.support_manual_input_service import ManualInputService
from tests.support_arxiv_adapter import ArxivParser
from tests.support_fakes import MockArxivAdapter, MockPaperRepository

def test_arxiv_parser():
    assert ArxivParser.parse("2401.12345") == "2401.12345"
    assert ArxivParser.parse("2401.12345v2") == "2401.12345v2"
    assert ArxivParser.parse("https://arxiv.org/abs/2401.12345") == "2401.12345"
    assert ArxivParser.parse("https://arxiv.org/pdf/2401.12345.pdf") == "2401.12345"
    assert ArxivParser.parse("invalid_url") is None

def test_tc001_valid_arxiv_id_accepted():
    repo = MockPaperRepository()
    svc = ManualInputService(repo=repo, arxiv_adapter=MockArxivAdapter())
    result = svc.process_input("t1", "u1", "2402.11111")
    
    assert result.status == "success"
    assert result.paper is not None
    assert result.paper.arxiv_id == "2402.11111"
    assert result.paper.status == PaperStatus.PENDING_TRIAGE

def test_tc002_invalid_url_rejected():
    repo = MockPaperRepository()
    svc = ManualInputService(repo=repo, arxiv_adapter=MockArxivAdapter())
    result = svc.process_input("t1", "u1", "not-an-arxiv-id")
    
    assert result.status == "error"
    assert "Invalid" in result.message

def test_tc003_existing_report_redirects():
    repo = MockPaperRepository()
    paper = Paper(
        id="p1", tenant_id="t1", user_id="u1", arxiv_id="2402.11111",
        status=PaperStatus.REPORT_READY, version=1
    )
    repo.save(paper)
    
    svc = ManualInputService(repo=repo, arxiv_adapter=MockArxivAdapter())
    result = svc.process_input("t1", "u1", "2402.11111")
    
    assert result.status == "redirect"
    assert result.existing_paper_id == "p1"

def test_tc004_latest_revision_selected():
    repo = MockPaperRepository()
    svc = ManualInputService(repo=repo, arxiv_adapter=MockArxivAdapter())
    # 2401.12345 is mocked to resolve to v2
    result = svc.process_input("t1", "u1", "2401.12345")
    
    assert result.status == "success"
    assert result.paper.arxiv_id == "2401.12345v2"
    # Should have a warning about multiple versions
    assert any("selected automatically" in w for w in result.warnings)

def test_withdrawn_paper_warning():
    repo = MockPaperRepository()
    svc = ManualInputService(repo=repo, arxiv_adapter=MockArxivAdapter())
    # 9999.99999 is mocked as withdrawn
    result = svc.process_input("t1", "u1", "9999.99999")
    
    assert result.status == "success"
    assert any("withdrawn" in w for w in result.warnings)
