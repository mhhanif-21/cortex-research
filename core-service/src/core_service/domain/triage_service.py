from abc import ABC, abstractmethod
from typing import Optional
import time
import base64
import json
from contracts.api.v1.papers import TriageRequest, TriageResult
from core_service.domain.paper import TriageDecision, TriageAction, ScoreSource, PaperStatus
from core_service.domain.paper_repository import get_paper_repo, PaperRepository
from core_service.domain.settings_repository import get_settings_repo, SettingsRepository
from core_service.domain.quota_service import get_quota_service, QuotaService
from core_service.domain.exclusion_repository import get_exclusion_repo, ExclusionRepository

UNDO_WINDOW_SECONDS = 60

class PaperNotFoundError(Exception):
    def __init__(self, paper_id: str):
        super().__init__(f"Paper not found: {paper_id}")

class UndoExpiredError(Exception):
    def __init__(self):
        super().__init__("Undo window has expired")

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

    @abstractmethod
    def undo_triage(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        undo_token: str
    ) -> None:
        pass

class DefaultTriageService(TriageService):
    def __init__(
        self, 
        repo: Optional[PaperRepository] = None,
        settings_repo: Optional[SettingsRepository] = None,
        quota_service: Optional[QuotaService] = None,
        exclusion_repo: Optional[ExclusionRepository] = None
    ):
        self.repo = repo or get_paper_repo()
        self.settings_repo = settings_repo or get_settings_repo()
        self.quota_service = quota_service or get_quota_service()
        self.exclusion_repo = exclusion_repo or get_exclusion_repo()

    def triage_paper(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        request: TriageRequest,
        idempotency_key: str
    ) -> TriageResult:
        paper = self.repo.get_paper(tenant_id, paper_id)
        if not paper:
            raise PaperNotFoundError(paper_id)

        # Check quota for accept action (BIZ-011)
        action = TriageAction(request.action)
        if action == TriageAction.ACCEPT and not self.quota_service.has_llm_quota(tenant_id):
            action = TriageAction.DEFER

        score_source = ScoreSource(request.score_source) if request.score_source else None

        # Convert request to domain value object
        decision = TriageDecision(
            action=action,
            interest_score=request.interest_score,
            score_source=score_source
        )

        # Get user settings to check if training mode is enabled
        settings = self.settings_repo.get_settings(tenant_id, user_id)
        training_enabled = False
        if settings and settings.personalization_config:
            training_enabled = settings.personalization_config.get("training_enabled", False)

        # Apply state transition
        paper.apply_triage(decision, training_enabled=training_enabled)

        # Handle exclusions
        if decision.action == TriageAction.REJECT:
            self.exclusion_repo.add_exclusion(tenant_id, user_id, paper_id, "user_rejected")

        # Save to repository
        self.repo.save(paper)

        # Generate undo token
        token_payload = {"paper_id": paper.id, "ts": int(time.time()), "action": decision.action.value}
        undo_token = base64.b64encode(json.dumps(token_payload).encode()).decode()

        return TriageResult(
            paper_id=paper.id,
            action=decision.action.value,
            interest_score=decision.interest_score,
            score_source=decision.score_source.value if decision.score_source else None,
            version=paper.version,
            undo_token=undo_token
        )

    def undo_triage(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        undo_token: str
    ) -> None:
        paper = self.repo.get_paper(tenant_id, paper_id)
        if not paper:
            raise PaperNotFoundError(paper_id)

        # Validate token
        try:
            payload = json.loads(base64.b64decode(undo_token.encode()).decode())
            if payload.get("paper_id") != paper_id:
                raise ValueError("Invalid token for this paper")
            
            ts = payload.get("ts", 0)
            if int(time.time()) - ts > UNDO_WINDOW_SECONDS:
                raise UndoExpiredError()
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
            raise ValueError("Invalid undo token format")

        # Remember status to know if we need to remove exclusion
        was_rejected = (paper.status == PaperStatus.REJECTED)

        # Undo the state transition
        paper.undo_triage()
        
        # Reverse exclusion if it was rejected
        if was_rejected:
            self.exclusion_repo.remove_exclusion(tenant_id, user_id, paper_id)

        self.repo.save(paper)

_triage_service: Optional[TriageService] = None

def get_triage_service() -> TriageService:
    global _triage_service
    if not _triage_service:
        _triage_service = DefaultTriageService()
    return _triage_service

def set_triage_service(service: Optional[TriageService]):
    global _triage_service
    _triage_service = service
