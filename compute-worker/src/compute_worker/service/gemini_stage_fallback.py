"""Bounded Gemini-model fallback for the v2 HTML report pipeline.

This module is deliberately not wired to the legacy report state graph.  It
operates on an injected transport so CI can verify the exact failure policy
without a live provider call or a secret.
"""

from __future__ import annotations

from compute_worker.service.gemini_stage_fallback_client import (
    GeminiStageFallbackClient,
)
from compute_worker.service.gemini_stage_fallback_types import (
    DEFAULT_MAX_INPUT_CHARACTERS,
    DEFAULT_PROVIDER_REQUEST_CAP,
    DEFAULT_STAGE_TIMEOUT_SECONDS,
    GEMINI_MODEL_FALLBACK_SEQUENCE,
    LOGGER,
    PLAN_TIMEOUT_SECONDS,
    WRITE_REPAIR_TIMEOUT_SECONDS,
    GeminiApprovalError,
    GeminiCredentialError,
    GeminiInputTooLargeError,
    GeminiProviderBudgetExceededError,
    GeminiProviderExhaustedError,
    GeminiProviderFatalError,
    GeminiRequestInvalidError,
    GeminiStageError,
    GeminiStageResponse,
    GeminiStageTransport,
    PayloadT,
    ProviderRequestBudget,
    StageInvocationResult,
    StagePayloadValidator,
    _hash_body,
    timeout_for_stage,
)
from compute_worker.service.gemini_stage_normalization import (
    _normalize_section_bodies,
    _normalize_structure_plan,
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
    "PLAN_TIMEOUT_SECONDS",
    "ProviderRequestBudget",
    "StageInvocationResult",
    "WRITE_REPAIR_TIMEOUT_SECONDS",
    "timeout_for_stage",
]
