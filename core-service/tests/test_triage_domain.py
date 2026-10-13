import pytest
from core_service.domain.paper import Paper, PaperStatus, TriageDecision, TriageAction, InvalidTransitionError, ScoreSource
from core_service.domain.triage_service import DefaultTriageService
from core_service.domain.settings_repository import SettingsRepository
from contracts.api.v1 import UserSettings, TriageRequest
from tests.support_fakes import MockExclusionRepository, MockPaperRepository, MockQuotaService
from core_service.domain.triage_service import UndoExpiredError
import time
import base64
import json


@pytest.fixture(autouse=True)
def undo_secret(monkeypatch):
    monkeypatch.setenv("UNDO_SECRET_KEY", "unit-test-undo-secret-0123456789abcdef")


def create_paper(status: PaperStatus) -> Paper:
    return Paper(
        id="p1",
        tenant_id="t1",
        user_id="u1",
        arxiv_id="arxiv:1",
        status=status,
        version=1
    )

class MockSettingsRepo(SettingsRepository):
    def __init__(self, training_enabled: bool):
        self.training_enabled = training_enabled

    async def get_settings(self, tenant_id: str, user_id: str) -> UserSettings:
        return UserSettings(
            timezone="UTC",
            fetch_time="08:00",
            notification_time="09:00",
            personalization_config={"training_enabled": self.training_enabled}
        )

    async def update_settings(self, tenant_id, user_id, patch):
        pass

def test_triage_accept_transition():
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    decision = TriageDecision(action=TriageAction.ACCEPT, interest_score=8, score_source=ScoreSource.MANUAL)
    paper.apply_triage(decision, training_enabled=True)
    assert paper.status == PaperStatus.ACCEPTED
    assert paper.version == 2

def test_tc001_manual_score_required_when_training_enabled():
    # TC-001: manual score required when training enabled
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    decision = TriageDecision(action=TriageAction.ACCEPT, interest_score=None)
    with pytest.raises(ValueError, match="Interest score is required"):
        paper.apply_triage(decision, training_enabled=True)

def test_tc002_accept_proxy_score():
    # TC-002: accept proxy score in 7-10
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    decision = TriageDecision(action=TriageAction.ACCEPT, interest_score=None)
    paper.apply_triage(decision, training_enabled=False)
    assert paper.status == PaperStatus.ACCEPTED
    assert decision.interest_score == 8
    assert decision.score_source == ScoreSource.LLM_PROXY

def test_tc003_reject_proxy_score():
    # TC-003: reject proxy score in 1-6
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    decision = TriageDecision(action=TriageAction.REJECT, interest_score=None)
    paper.apply_triage(decision, training_enabled=False)
    assert paper.status == PaperStatus.REJECTED
    assert decision.interest_score == 3
    assert decision.score_source == ScoreSource.LLM_PROXY

@pytest.mark.asyncio
async def test_tc004_accept_quota_exhausted_defers():
    # TC-004: accept quota exhausted defers
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    repo = MockPaperRepository()
    repo.save(paper)
    settings_repo = MockSettingsRepo(training_enabled=False)
    quota_service = MockQuotaService(has_quota=False)
    exclusion_repo = MockExclusionRepository()

    svc = DefaultTriageService(
        repo=repo,
        settings_repo=settings_repo,
        quota_service=quota_service,
        exclusion_repo=exclusion_repo,
    )
    request = TriageRequest(action="accept", interest_score=None)
    
    result = await svc.triage_paper("t1", "u1", "p1", request, "key")
    assert result.action == "defer"
    assert result.interest_score == 8
    assert result.score_source == "llm_proxy"
    
    saved_paper = repo.get_paper("t1", "p1")
    assert saved_paper.status == PaperStatus.DEFERRED

@pytest.mark.asyncio
async def test_s4t03_tc001_undo_within_window_succeeds():
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    repo = MockPaperRepository()
    repo.save(paper)
    settings_repo = MockSettingsRepo(training_enabled=False)
    quota_service = MockQuotaService(has_quota=True)
    exclusion_repo = MockExclusionRepository()
    
    svc = DefaultTriageService(repo=repo, settings_repo=settings_repo, quota_service=quota_service, exclusion_repo=exclusion_repo)
    request = TriageRequest(action="accept", interest_score=8)
    
    result = await svc.triage_paper("t1", "u1", "p1", request, "key")
    
    await svc.undo_triage("t1", "u1", "p1", result.undo_token)
    
    saved_paper = repo.get_paper("t1", "p1")
    assert saved_paper.status == PaperStatus.PENDING_TRIAGE

@pytest.mark.asyncio
async def test_s4t03_tc002_undo_expired():
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    repo = MockPaperRepository()
    repo.save(paper)
    svc = DefaultTriageService(repo=repo, settings_repo=MockSettingsRepo(False), quota_service=MockQuotaService(True), exclusion_repo=MockExclusionRepository())
    
    # Create an expired token manually and sign it properly
    token_payload = {"paper_id": paper.id, "user_id": "u1", "ts": int(time.time()) - 61, "action": "accept"}
    token_payload["sig"] = svc._sign_payload(token_payload)
    undo_token = base64.urlsafe_b64encode(json.dumps(token_payload).encode()).decode()

    with pytest.raises(UndoExpiredError):
        await svc.undo_triage("t1", "u1", "p1", undo_token)

def test_s4t03_tc003_rejected_list_last_7_days():
    repo = MockPaperRepository()
    p1 = create_paper(PaperStatus.REJECTED)
    p2 = create_paper(PaperStatus.ACCEPTED)
    p2.id = "p2"
    repo.save(p1)
    repo.save(p2)
    
    rejected = repo.get_recent_rejected_papers("t1", "u1")
    assert len(rejected) == 1
    assert rejected[0].id == "p1"

@pytest.mark.asyncio
async def test_s4t03_tc004_undo_reject_removes_exclusion():
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    repo = MockPaperRepository()
    repo.save(paper)
    exclusion_repo = MockExclusionRepository()
    svc = DefaultTriageService(repo=repo, settings_repo=MockSettingsRepo(False), quota_service=MockQuotaService(True), exclusion_repo=exclusion_repo)
    
    result = await svc.triage_paper("t1", "u1", "p1", TriageRequest(action="reject", interest_score=3), "key")
    
    # Exclusion should exist
    assert ("t1", "u1", "p1") in exclusion_repo.exclusions
    
    # Undo
    await svc.undo_triage("t1", "u1", "p1", result.undo_token)
    
    # Exclusion should be removed
    assert ("t1", "u1", "p1") not in exclusion_repo.exclusions


@pytest.mark.asyncio
async def test_s4t03_undo_tamper_signature_fails():
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    repo = MockPaperRepository()
    repo.save(paper)
    svc = DefaultTriageService(repo=repo, settings_repo=MockSettingsRepo(False), quota_service=MockQuotaService(True), exclusion_repo=MockExclusionRepository())
    
    result = await svc.triage_paper("t1", "u1", "p1", TriageRequest(action="accept", interest_score=8), "key")
    
    # Decode and tamper payload
    import base64
    import json
    padding = '=' * (4 - len(result.undo_token) % 4)
    payload = json.loads(base64.urlsafe_b64decode((result.undo_token + padding).encode()).decode())
    
    # Change action maliciously
    payload["action"] = "reject"
    
    # Encode back without updating signature
    tampered_token = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    
    import pytest
    with pytest.raises(ValueError, match="Invalid signature"):
        await svc.undo_triage("t1", "u1", "p1", tampered_token)

@pytest.mark.asyncio
async def test_s4t03_undo_wrong_user_fails():
    paper = create_paper(PaperStatus.PENDING_TRIAGE)
    repo = MockPaperRepository()
    repo.save(paper)
    svc = DefaultTriageService(repo=repo, settings_repo=MockSettingsRepo(False), quota_service=MockQuotaService(True), exclusion_repo=MockExclusionRepository())
    
    result = await svc.triage_paper("t1", "u1", "p1", TriageRequest(action="accept", interest_score=8), "key")
    
    import pytest
    with pytest.raises(ValueError, match="Invalid token for this user"):
        await svc.undo_triage("t1", "u2", "p1", result.undo_token)
