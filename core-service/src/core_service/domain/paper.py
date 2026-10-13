"""Model domain paper dan status alur triage pengguna."""

from enum import Enum
from typing import Optional, List
from pydantic import BaseModel, Field

class PaperStatus(str, Enum):
    """
    State machine for Paper.
    Transitions:
    - DISCOVERED -> OFFERED
    - OFFERED -> PENDING_TRIAGE
    - PENDING_TRIAGE -> ACCEPTED | DEFERRED | REJECTED
    - ACCEPTED -> PROCESSING
    - PROCESSING -> REPORT_READY | REPORT_FAILED
    - DEFERRED -> PENDING_TRIAGE
    - REPORT_FAILED -> PROCESSING
    """
    DISCOVERED = "DISCOVERED"
    OFFERED = "OFFERED"
    PENDING_TRIAGE = "PENDING_TRIAGE"
    ACCEPTED = "ACCEPTED"
    PROCESSING = "PROCESSING"
    DEFERRED = "DEFERRED"
    REJECTED = "REJECTED"
    REPORT_READY = "REPORT_READY"
    REPORT_FAILED = "REPORT_FAILED"

class TriageAction(str, Enum):
    """Aksi triage yang tersedia untuk sebuah paper."""
    ACCEPT = "accept"
    REJECT = "reject"
    DEFER = "defer"

class ScoreSource(str, Enum):
    """Sumber label skor kanonik: manual pengguna atau proxy deterministik LLM."""

    MANUAL = "manual"
    LLM_PROXY = "llm_proxy"

PROXY_ACCEPT_DEFER_RANGE = (7, 10)
PROXY_REJECT_RANGE = (1, 6)
PROXY_ACCEPT_DEFER_SCORE = 8
PROXY_REJECT_SCORE = 3

class TriageDecision(BaseModel):
    """
    Value object representing a user's (or proxy LLM's) decision on a paper.
    Validates interest score ranges based on BIZ-013.
    """
    action: TriageAction
    interest_score: Optional[int] = Field(None, ge=1, le=10)
    score_source: Optional[ScoreSource] = None

    def proxy_range(self) -> tuple[int, int]:
        """Mengembalikan rentang skor proxy yang diwajibkan untuk aksi triase."""

        if self.action == TriageAction.REJECT:
            return PROXY_REJECT_RANGE
        return PROXY_ACCEPT_DEFER_RANGE

    def validate_decision(self, training_enabled: bool = False):
        """
        Ensures the decision has valid score ranges for the action.
        Applies proxy score if manual score is missing and training is disabled.
        """
        if training_enabled:
            if self.interest_score is None:
                raise ValueError("Interest score is required when training is enabled")
            if self.score_source != ScoreSource.MANUAL:
                self.score_source = ScoreSource.MANUAL
        else:
            if self.interest_score is None:
                self.score_source = ScoreSource.LLM_PROXY
                if self.action in [TriageAction.ACCEPT, TriageAction.DEFER]:
                    self.interest_score = PROXY_ACCEPT_DEFER_SCORE
                elif self.action == TriageAction.REJECT:
                    self.interest_score = PROXY_REJECT_SCORE
            if self.score_source == ScoreSource.LLM_PROXY and self.interest_score is not None:
                # Skor proxy wajib konsisten dengan rentang BIZ-013 sebelum dipakai sebagai label.
                low, high = self.proxy_range()
                if not low <= self.interest_score <= high:
                    raise ValueError("Proxy interest score is outside the BIZ-013 range")

class InvalidTransitionError(Exception):
    """Kesalahan transisi status paper yang tidak sah."""
    def __init__(self, from_status: PaperStatus, action: str):
        super().__init__(f"Invalid transition from {from_status} via {action}")
        self.from_status = from_status
        self.action = action

class Paper(BaseModel):
    """
    Core Domain Entity for Paper.
    Enforces state transitions internally.
    """
    id: str
    tenant_id: str
    user_id: str
    arxiv_id: str
    status: PaperStatus
    version: int
    
    # Other metadata can be added as needed, but focusing on state machine for S4-T01.
    title: str = ""
    authors: List[str] = Field(default_factory=list)
    abstract_en: str = ""
    
    def offer(self):
        """Memindahkan paper dari status ditemukan ke status ditawarkan."""
        if self.status != PaperStatus.DISCOVERED:
            raise InvalidTransitionError(self.status, "offer")
        self.status = PaperStatus.OFFERED
        self.version += 1

    def mark_pending_triage(self):
        """Memindahkan paper ke status menunggu triage."""
        if self.status != PaperStatus.OFFERED and self.status != PaperStatus.DEFERRED:
            raise InvalidTransitionError(self.status, "mark_pending_triage")
        self.status = PaperStatus.PENDING_TRIAGE
        self.version += 1

    def apply_triage(self, decision: TriageDecision, training_enabled: bool = False):
        """
        Applies a triage decision to the paper, advancing its state.
        Validates that triage can only be applied from PENDING_TRIAGE.
        """
        decision.validate_decision(training_enabled)
        
        if self.status != PaperStatus.PENDING_TRIAGE:
            raise InvalidTransitionError(self.status, decision.action.value)
            
        if decision.action == TriageAction.ACCEPT:
            self.status = PaperStatus.ACCEPTED
        elif decision.action == TriageAction.DEFER:
            self.status = PaperStatus.DEFERRED
        elif decision.action == TriageAction.REJECT:
            self.status = PaperStatus.REJECTED
        else:
            raise ValueError(f"Unknown action {decision.action}")
            
        self.version += 1

    def undo_triage(self):
        """
        Reverts a triaged paper back to PENDING_TRIAGE.
        Only valid if the paper is currently ACCEPTED, DEFERRED, or REJECTED.
        """
        if self.status not in [PaperStatus.ACCEPTED, PaperStatus.DEFERRED, PaperStatus.REJECTED]:
            raise InvalidTransitionError(self.status, "undo_triage")
        self.status = PaperStatus.PENDING_TRIAGE
        self.version += 1

    def mark_processing(self):
        """Memindahkan paper ke status sedang diproses."""
        if self.status not in [PaperStatus.ACCEPTED, PaperStatus.REPORT_FAILED, PaperStatus.DEFERRED]:
            raise InvalidTransitionError(self.status, "mark_processing")
        self.status = PaperStatus.PROCESSING
        self.version += 1

    def mark_report_ready(self):
        """Memindahkan paper ke status laporan siap."""
        if self.status != PaperStatus.PROCESSING:
            raise InvalidTransitionError(self.status, "mark_report_ready")
        self.status = PaperStatus.REPORT_READY
        self.version += 1

    def mark_report_failed(self):
        """Memindahkan paper ke status laporan gagal."""
        if self.status != PaperStatus.PROCESSING:
            raise InvalidTransitionError(self.status, "mark_report_failed")
        self.status = PaperStatus.REPORT_FAILED
        self.version += 1
