"""Klien fallback Gemini bertingkat untuk pipeline report v2."""

from __future__ import annotations

import json
from typing import Mapping

from contracts.report_pipeline_v2 import (
    PipelineStage,
    ProviderAttemptArtifact,
)

from compute_worker.service.gemini_stage_attempt import GeminiStageAttemptMixin
from compute_worker.service.gemini_stage_fallback_types import (
    DEFAULT_MAX_INPUT_CHARACTERS,
    GEMINI_MODEL_FALLBACK_SEQUENCE,
    GeminiApprovalError,
    GeminiCredentialError,
    GeminiInputTooLargeError,
    GeminiProviderBudgetExceededError,
    GeminiProviderExhaustedError,
    GeminiProviderFatalError,
    GeminiRequestInvalidError,
    ProviderRequestBudget,
    StageInvocationResult,
    StagePayloadValidator,
    GeminiStageTransport,
    GeminiStageCancelledError,
    timeout_for_stage,
)



class GeminiStageFallbackClient(GeminiStageAttemptMixin):
    """Menerapkan fallback model hanya pada kondisi yang diizinkan dan budget request yang tersedia."""

    def __init__(
        self,
        *,
        transport: GeminiStageTransport,
        api_key: str,
        live_approved: bool,
        budget: ProviderRequestBudget | None = None,
        models: tuple[str, ...] = GEMINI_MODEL_FALLBACK_SEQUENCE,
        max_input_characters: int = DEFAULT_MAX_INPUT_CHARACTERS,
    ) -> None:
        """Mengikat transport, api_key, live_approved, budget, models, max_input_characters untuk operasi GeminiStageFallbackClient."""
        if not models or any(not model.strip() for model in models):
            raise ValueError("at least one non-blank Gemini model is required")
        if max_input_characters <= 0:
            raise ValueError("max input characters must be positive")
        self._transport = transport
        self._api_key = api_key.strip()
        self._live_approved = live_approved
        self._budget = budget or ProviderRequestBudget()
        self._models = models
        self._max_input_characters = max_input_characters

    @property
    def budget(self) -> ProviderRequestBudget:
        """Mengembalikan anggaran permintaan provider yang aktif."""
        return self._budget

    async def invoke(
        self, *, stage: PipelineStage, request_payload: Mapping[str, object],
        validator: StagePayloadValidator,
    ) -> StageInvocationResult:
        """Mereservasi budget dan menerapkan fallback hanya pada kategori yang diizinkan."""
        self._validate_preflight(request_payload)
        timeout_seconds = timeout_for_stage(stage)
        attempts: list[ProviderAttemptArtifact] = []
        for model in self._models:
            try:
                request_number = self._budget.reserve()
            except GeminiProviderBudgetExceededError as exc:
                raise GeminiProviderBudgetExceededError(tuple(attempts)) from exc
            try:
                payload, attempt = await self._invoke_model(
                    stage=stage, model=model, request_payload=request_payload,
                    validator=validator, timeout_seconds=timeout_seconds,
                    request_number=request_number,
                )
            except GeminiStageCancelledError as exc:
                raise GeminiStageCancelledError((*attempts, *exc.attempts)) from exc
            attempts.append(attempt)
            if attempt.status == "succeeded":
                return StageInvocationResult(
                    stage=stage, payload=payload, effective_model=model,
                    timeout_seconds=timeout_seconds, attempts=tuple(attempts),
                )
            if attempt.status != "fallback_eligible_failure":
                raise GeminiProviderFatalError(attempt.failure_kind or "provider_http_error", tuple(attempts))
        raise GeminiProviderExhaustedError(tuple(attempts))

    def _validate_preflight(self, request_payload: Mapping[str, object]) -> None:
        """Memvalidasi konfigurasi permintaan sebelum budget dan panggilan provider dipakai."""
        if not self._live_approved:
            raise GeminiApprovalError("live Gemini approval is required")
        if not self._api_key:
            raise GeminiCredentialError("Gemini credential is not configured")
        try:
            canonical = json.dumps(
                request_payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        except (TypeError, ValueError) as exc:
            raise GeminiRequestInvalidError("stage request payload is not serialisable") from exc
        if len(canonical) > self._max_input_characters:
            raise GeminiInputTooLargeError("stage input exceeds the configured hard limit")
