"""Fallback model Gemini terbatas untuk pipeline laporan HTML v2."""

from __future__ import annotations

from compute_worker.service.gemini_stage_fallback_client import (
    GeminiStageFallbackClient,
)
from compute_worker.service.gemini_stage_fallback_types import (
    DEFAULT_MAX_INPUT_CHARACTERS,
    DEFAULT_PROVIDER_REQUEST_CAP,
    DEFAULT_STAGE_TIMEOUT_SECONDS,
    GEMINI_MODEL_FALLBACK_SEQUENCE,
    PLAN_TIMEOUT_SECONDS,
    WRITE_REPAIR_TIMEOUT_SECONDS,
    GeminiApprovalError,
    GeminiCredentialError,
    GeminiInputTooLargeError,
    GeminiProviderBudgetExceededError,
    GeminiProviderExhaustedError,
    GeminiProviderFatalError,
    GeminiRequestInvalidError,
    GeminiStageResponse,
    GeminiStageCancelledError,
    GeminiStageTransport,
    ProviderRequestBudget,
    StageInvocationResult,
    timeout_for_stage,
)


__all__ = [
    "DEFAULT_MAX_INPUT_CHARACTERS",
    "DEFAULT_PROVIDER_REQUEST_CAP",
    "DEFAULT_STAGE_TIMEOUT_SECONDS",
    "GEMINI_MODEL_FALLBACK_SEQUENCE",
    "GeminiApprovalError",
    "GeminiCredentialError",
    "GeminiInputTooLargeError",
    "GeminiProviderBudgetExceededError",
    "GeminiProviderExhaustedError",
    "GeminiProviderFatalError",
    "GeminiRequestInvalidError",
    "GeminiStageFallbackClient",
    "GeminiStageResponse",
    "GeminiStageCancelledError",
    "GeminiStageTransport",
    "PLAN_TIMEOUT_SECONDS",
    "ProviderRequestBudget",
    "StageInvocationResult",
    "WRITE_REPAIR_TIMEOUT_SECONDS",
    "timeout_for_stage",
]
