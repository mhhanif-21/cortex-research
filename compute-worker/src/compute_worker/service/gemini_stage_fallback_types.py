"""Tipe, konstanta, dan pengecualian untuk fallback bertingkat Gemini."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import hashlib
import logging
import asyncio
from typing import Any, Generic, TypeVar

from contracts.report_pipeline_v2 import (
    PipelineStage,
    ProviderAttemptArtifact,
)


LOGGER = logging.getLogger(__name__)


GEMINI_MODEL_FALLBACK_SEQUENCE: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
)
PLAN_TIMEOUT_SECONDS = 90.0
WRITE_REPAIR_TIMEOUT_SECONDS = 150.0
# The owner locked the plan/write values. Evaluator and signal use this
# prototype default until their production configuration is introduced.
DEFAULT_STAGE_TIMEOUT_SECONDS = 60.0
DEFAULT_PROVIDER_REQUEST_CAP = 30
DEFAULT_MAX_INPUT_CHARACTERS = 240_000

_PLAN_STAGES = frozenset({"1a_content_plan", "1b_structure_plan", "studio_plan"})
_WRITE_REPAIR_STAGES = frozenset({"3_write", "4b_repair", "studio_write"})
_FORMAT_WRITE_STAGES = frozenset(
    {
        "format_outline",
        "format_prose",
        "format_aspect_lines",
        "format_note",
        "format_number_rows",
        "format_number_sections",
        "format_number_rules",
        "format_review_claims",
        "format_review_answers",
        "format_review_sections",
    }
)
_STOP_FINISH_REASONS = frozenset({"stop", "stopped", "finish", "finished"})


class GeminiStageError(RuntimeError):
    """Base error with redacted, safe metadata only."""


class GeminiCredentialError(GeminiStageError):
    """Raised before transport when Gemini credentials are absent."""


class GeminiApprovalError(GeminiStageError):
    """Raised before transport when live provider approval is absent."""


class GeminiInputTooLargeError(GeminiStageError):
    """Raised before transport when canonical request input exceeds the bound."""


class GeminiRequestInvalidError(GeminiStageError):
    """Raised before transport for an unserialisable stage payload."""


class GeminiProviderFatalError(GeminiStageError):
    """A non-fallback provider outcome and attempts observed so far."""

    def __init__(
        self,
        failure_kind: str,
        attempts: tuple[ProviderAttemptArtifact, ...],
    ) -> None:
        """Menetapkan pesan dan metadata kegagalan GeminiProviderFatalError dari parameter konstruktor."""
        super().__init__(f"Gemini stage failed directly: {failure_kind}")
        self.failure_kind = failure_kind
        self.attempts = attempts


class GeminiProviderExhaustedError(GeminiStageError):
    """Every configured model returned a fallback-eligible failure."""

    def __init__(self, attempts: tuple[ProviderAttemptArtifact, ...]) -> None:
        """Menetapkan pesan dan metadata kegagalan GeminiProviderExhaustedError dari parameter konstruktor."""
        super().__init__("Gemini stage exhausted the configured fallback sequence")
        self.attempts = attempts


class GeminiProviderBudgetExceededError(GeminiStageError):
    """The shared request budget stopped a call before it was sent."""

    def __init__(self, attempts: tuple[ProviderAttemptArtifact, ...]) -> None:
        """Menetapkan pesan dan metadata kegagalan GeminiProviderBudgetExceededError dari parameter konstruktor."""
        super().__init__("Gemini provider request budget is exhausted")
        self.attempts = attempts


class GeminiStageCancelledError(asyncio.CancelledError):
    """Meneruskan cancellation beserta lineage panggilan yang benar-benar sudah dikirim."""

    def __init__(self, attempts: tuple[ProviderAttemptArtifact, ...]) -> None:
        """Menyimpan metadata aman tanpa mengubah cancellation menjadi kegagalan fallback."""
        super().__init__("Gemini stage cancelled")
        self.attempts = attempts


@dataclass(frozen=True)
class GeminiStageResponse:
    """A provider-envelope-independent response used by the v2 boundary."""

    status_code: int
    body: str = ""
    finish_reason: str | None = "STOP"


PayloadT = TypeVar("PayloadT")


@dataclass(frozen=True)
class StageInvocationResult(Generic[PayloadT]):
    """Validated v2 payload plus redacted provider attempt lineage."""

    stage: PipelineStage
    payload: PayloadT
    effective_model: str
    timeout_seconds: float
    attempts: tuple[ProviderAttemptArtifact, ...]


GeminiStageTransport = Callable[
    [str, Mapping[str, object], float], Awaitable[GeminiStageResponse]
]
StagePayloadValidator = Callable[[Mapping[str, object]], Any]


class ProviderRequestBudget:
    """One shared cap; every actual model call consumes exactly one slot."""

    def __init__(self, cap: int = DEFAULT_PROVIDER_REQUEST_CAP) -> None:
        """Mengikat cap untuk operasi ProviderRequestBudget."""
        if cap <= 0:
            raise ValueError("provider request cap must be positive")
        self._cap = cap
        self._used = 0

    @property
    def cap(self) -> int:
        """Mengembalikan batas maksimum permintaan provider."""
        return self._cap

    @property
    def used(self) -> int:
        """Mengembalikan jumlah permintaan provider yang telah terpakai."""
        return self._used

    def reserve(self) -> int:
        """Mereservasi satu permintaan provider dan menaikkan pemakaian."""
        if self._used >= self._cap:
            raise GeminiProviderBudgetExceededError(())
        self._used += 1
        return self._used


def timeout_for_stage(stage: PipelineStage) -> float:
    """Return the owner-locked timeout or the temporary explicit default."""

    studio_timeouts = {"studio_chat": 45.0, "studio_plan": 45.0, "studio_write": 120.0, "studio_evaluate": 45.0}
    if stage in studio_timeouts:
        return studio_timeouts[stage]
    if stage in _PLAN_STAGES:
        return PLAN_TIMEOUT_SECONDS
    if stage in _WRITE_REPAIR_STAGES or stage in _FORMAT_WRITE_STAGES:
        return WRITE_REPAIR_TIMEOUT_SECONDS
    return DEFAULT_STAGE_TIMEOUT_SECONDS


def _hash_body(body: str) -> str:
    """Menghitung hash payload provider untuk lineage tanpa menyimpan kontennya."""
    return f"sha256:{hashlib.sha256(body.encode('utf-8')).hexdigest()}"
