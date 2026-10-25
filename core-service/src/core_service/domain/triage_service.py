"""Layanan domain triage paper beserta aturan kuota dan pengecualian."""

from abc import ABC, abstractmethod
from typing import Optional
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding
import time
import base64
import json
import hmac
import hashlib
import os
from contracts.api.v1.papers import TriageRequest, TriageResult
from core_service.domain.paper import TriageDecision, TriageAction, ScoreSource, PaperStatus
from core_service.domain.paper_repository import get_paper_repo, PaperRepository
from core_service.domain.settings_repository import get_settings_repo, SettingsRepository
from core_service.domain.quota_service import get_quota_service, QuotaService
from core_service.domain.exclusion_repository import get_exclusion_repo, ExclusionRepository

UNDO_WINDOW_SECONDS = 60


def _undo_secret_key() -> bytes:
    """Membaca kunci HMAC undo dari environment dan gagal tertutup bila kosong."""

    secret = os.environ.get("UNDO_SECRET_KEY", "").strip()
    if not secret:
        raise RuntimeError("UNDO_SECRET_KEY must be configured for undo token signing")
    return secret.encode()

class PaperNotFoundError(Exception):
    """Kesalahan saat paper tidak ditemukan."""
    def __init__(self, paper_id: str):
        """Menetapkan pesan dan metadata kegagalan PaperNotFoundError dari parameter konstruktor."""
        super().__init__(f"Paper not found: {paper_id}")

class UndoExpiredError(Exception):
    """Kesalahan saat jendela pembatalan triage telah kedaluwarsa."""
    def __init__(self):
        """Menetapkan pesan dan metadata kegagalan UndoExpiredError dari parameter konstruktor."""
        super().__init__("Undo window has expired")

class TriageService(ABC):
    """Antarmuka layanan triage paper."""
    @abstractmethod
    async def triage_paper(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        request: TriageRequest,
        idempotency_key: str
    ) -> TriageResult:
        """Menerapkan keputusan triage pada sebuah paper."""
        pass

    @abstractmethod
    async def undo_triage(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        undo_token: str
    ) -> None:
        """Membatalkan keputusan triage pada sebuah paper."""
        pass

class DefaultTriageService(TriageService):
    """Implementasi triage default dengan repo in-memory dan kuota."""
    def __init__(
        self, 
        repo: Optional[PaperRepository] = None,
        settings_repo: Optional[SettingsRepository] = None,
        quota_service: Optional[QuotaService] = None,
        exclusion_repo: Optional[ExclusionRepository] = None
    ):
        """Mengikat repo, settings_repo, quota_service, exclusion_repo untuk operasi DefaultTriageService."""
        self.repo = repo or get_paper_repo()
        self.settings_repo = settings_repo or get_settings_repo()
        self.quota_service = quota_service or get_quota_service()
        self.exclusion_repo = exclusion_repo or get_exclusion_repo()

    def _sign_payload(self, payload: dict) -> str:
        """Menandatangani payload undo dengan kunci HMAC dari environment."""

        # Sort keys to ensure consistent JSON representation for signing
        msg = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
        return hmac.new(_undo_secret_key(), msg, hashlib.sha256).hexdigest()

    async def triage_paper(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        request: TriageRequest,
        idempotency_key: str
    ) -> TriageResult:
        """Menerapkan triage pada paper beserta validasi kuota dan pembuatan token undo."""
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
        settings = await self.settings_repo.get_settings(tenant_id, user_id)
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
        token_payload = {
            "paper_id": paper.id, 
            "user_id": user_id,
            "ts": int(time.time()), 
            "action": decision.action.value
        }
        sig = self._sign_payload(token_payload)
        token_payload["sig"] = sig
        undo_token = base64.urlsafe_b64encode(json.dumps(token_payload).encode()).decode()

        return TriageResult(
            paper_id=paper.id,
            action=decision.action.value,
            interest_score=decision.interest_score,
            score_source=decision.score_source.value if decision.score_source else None,
            version=paper.version,
            undo_token=undo_token
        )

    async def undo_triage(
        self, 
        tenant_id: str, 
        user_id: str, 
        paper_id: str, 
        undo_token: str
    ) -> None:
        """Membatalkan triage paper berdasarkan token undo yang valid."""
        paper = self.repo.get_paper(tenant_id, paper_id)
        if not paper:
            raise PaperNotFoundError(paper_id)

        # Decode token
        try:
            # Handle standard base64 or urlsafe transparently
            padding = '=' * (4 - len(undo_token) % 4)
            decoded_bytes = base64.urlsafe_b64decode((undo_token + padding).encode())
            payload = json.loads(decoded_bytes.decode())
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError, TypeError):
            raise ValueError("Invalid undo token format")
            
        # Validate signature and claims
        sig = payload.pop("sig", None)
        if not sig:
            raise ValueError("Missing signature")
            
        expected_sig = self._sign_payload(payload)
        if not hmac.compare_digest(sig, expected_sig):
            raise ValueError("Invalid signature")

        if payload.get("paper_id") != paper_id:
            raise ValueError("Invalid token for this paper")
        
        if payload.get("user_id") != user_id:
            raise ValueError("Invalid token for this user")
        
        ts = payload.get("ts", 0)
        if int(time.time()) - ts > UNDO_WINDOW_SECONDS:
            raise UndoExpiredError()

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
    """Mengambil layanan triage yang aktif."""
    service = get_runtime_binding("triage_service", _triage_service)
    if service is None:
        raise RuntimeError("TriageService is not configured")
    return service

def set_triage_service(service: Optional[TriageService]):
    """Menetapkan layanan triage yang aktif."""
    global _triage_service
    if set_runtime_binding("triage_service", service):
        return
    _triage_service = service


class PersistentTriageService(TriageService):
    """Production facade over the Asyncpg T05 transaction repository."""

    def __init__(self, repository, correlation_id) -> None:
        """Mengikat repository, correlation_id untuk operasi PersistentTriageService."""
        self._repository = repository
        self._correlation_id = correlation_id

    async def triage_paper(self, tenant_id: str, user_id: str, paper_id: str, request: TriageRequest, idempotency_key: str) -> TriageResult:
        """Menerapkan triage melalui repository transaksi persisten."""
        return await self._repository.apply(
            tenant_id=tenant_id, user_id=user_id, paper_id=paper_id, request=request,
            idempotency_key=idempotency_key, correlation_id=self._correlation_id(),
        )

    async def undo_triage(self, tenant_id: str, user_id: str, paper_id: str, undo_token: str) -> None:
        """Membatalkan triage melalui repository transaksi persisten."""
        await self._repository.undo(
            tenant_id=tenant_id, user_id=user_id, paper_id=paper_id, undo_token=undo_token,
            correlation_id=self._correlation_id(),
        )
