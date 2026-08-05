from abc import ABC, abstractmethod
from typing import Optional
from contracts.api.v1.papers import TriageRequest, TriageResult

class TriageService(ABC):
    @abstractmethod
    def triage_paper(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        request: TriageRequest,
        idempotency_key: str
    ) -> TriageResult:
        pass

class MockTriageService(TriageService):
    def triage_paper(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        request: TriageRequest,
        idempotency_key: str
    ) -> TriageResult:
        return TriageResult(
            paper_id=paper_id,
            action=request.action,
            interest_score=request.interest_score,
            score_source=request.score_source,
            version=request.base_version + 1 if request.base_version else 2
        )

_triage_service = MockTriageService()

def get_triage_service() -> TriageService:
    return _triage_service

def set_triage_service(service: Optional[TriageService]):
    global _triage_service
    _triage_service = service if service is not None else MockTriageService()
