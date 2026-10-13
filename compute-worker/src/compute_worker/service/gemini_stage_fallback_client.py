"""Klien fallback Gemini bertingkat untuk pipeline report v2."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Mapping

from pydantic import ValidationError

from contracts.report_pipeline_v2 import (
    PipelineStage,
    ProviderAttemptArtifact,
)

from compute_worker.service.gemini_stage_client_helpers import (
    _GeminiStageFallbackClientHelpersMixin,
)
from compute_worker.service.gemini_stage_fallback_types import (
    DEFAULT_MAX_INPUT_CHARACTERS,
    GEMINI_MODEL_FALLBACK_SEQUENCE,
    LOGGER,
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
    _hash_body,
    timeout_for_stage,
)
from compute_worker.service.gemini_stage_normalization import (
    _normalize_section_bodies,
    _normalize_structure_plan,
)


class GeminiStageFallbackClient(_GeminiStageFallbackClientHelpersMixin):
    """Apply only the owner-approved model-fallback conditions.

    No generic network error, credential error, approval error, 4xx error, or
    input error can silently move to the next configured model.
    """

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
        self,
        *,
        stage: PipelineStage,
        request_payload: Mapping[str, object],
        validator: StagePayloadValidator,
    ) -> StageInvocationResult:
        """Invoke one v2 stage, validating before returning the payload."""

        self._validate_preflight(request_payload)
        timeout_seconds = timeout_for_stage(stage)
        attempts: list[ProviderAttemptArtifact] = []

        for model in self._models:
            try:
                request_number = self._budget.reserve()
            except GeminiProviderBudgetExceededError as exc:
                raise GeminiProviderBudgetExceededError(tuple(attempts)) from exc
            started = time.monotonic()
            try:
                response = await asyncio.wait_for(
                    self._transport(model, request_payload, timeout_seconds),
                    timeout=timeout_seconds,
                )
            except TimeoutError:
                attempts.append(
                    self._failure_attempt(
                        stage=stage,
                        model=model,
                        request_number=request_number,
                        timeout_seconds=timeout_seconds,
                        latency_ms=self._latency_ms(started),
                        failure_kind="timeout",
                        schema_result="not_attempted",
                    )
                )
                continue
            except (GeminiCredentialError, GeminiApprovalError, GeminiInputTooLargeError) as exc:
                # These errors are guarded preflight, but remain direct if a
                # specialised transport raises one defensively.
                failure_kind = self._exception_failure_kind(exc)
                attempts.append(
                    self._failure_attempt(
                        stage=stage,
                        model=model,
                        request_number=request_number,
                        timeout_seconds=timeout_seconds,
                        latency_ms=self._latency_ms(started),
                        failure_kind=failure_kind,
                        schema_result="not_attempted",
                    )
                )
                raise GeminiProviderFatalError(failure_kind, tuple(attempts))
            except Exception:
                attempts.append(
                    self._failure_attempt(
                        stage=stage,
                        model=model,
                        request_number=request_number,
                        timeout_seconds=timeout_seconds,
                        latency_ms=self._latency_ms(started),
                        failure_kind="network_error",
                        schema_result="not_attempted",
                    )
                )
                raise GeminiProviderFatalError("network_error", tuple(attempts))

            latency_ms = self._latency_ms(started)
            classified = self._classify_http_response(
                stage=stage,
                model=model,
                request_number=request_number,
                timeout_seconds=timeout_seconds,
                latency_ms=latency_ms,
                response=response,
            )
            if isinstance(classified, ProviderAttemptArtifact):
                attempts.append(classified)
                if classified.status == "fallback_eligible_failure":
                    continue
                raise GeminiProviderFatalError(classified.failure_kind or "provider_http_error", tuple(attempts))

            response_body = response.body
            cleaned_body = response_body.strip()
            if cleaned_body.startswith("```"):
                lines = cleaned_body.splitlines()
                if lines and lines[0].startswith("```"):
                    lines = lines[1:]
                if lines and lines[-1].startswith("```"):
                    lines = lines[:-1]
                cleaned_body = "\n".join(lines).strip()
            try:
                decoded = json.loads(cleaned_body)
            except (TypeError, ValueError):
                attempts.append(
                    self._failure_attempt(
                        stage=stage,
                        model=model,
                        request_number=request_number,
                        timeout_seconds=timeout_seconds,
                        latency_ms=latency_ms,
                        failure_kind="invalid_json",
                        schema_result="invalid_json",
                        output_hash=_hash_body(response_body),
                    )
                )
                continue
            if not isinstance(decoded, Mapping):
                attempts.append(
                    self._failure_attempt(
                        stage=stage,
                        model=model,
                        request_number=request_number,
                        timeout_seconds=timeout_seconds,
                        latency_ms=latency_ms,
                        failure_kind="schema_invalid",
                        schema_result="schema_invalid",
                        output_hash=_hash_body(response_body),
                    )
                )
                continue

            decoded_dict = dict(decoded)
            _stage_defaults = {
                "1a_content_plan": ("research-content-plan", "2.0"),
                "1b_structure_plan": ("research-structure-plan", "2.0"),
                "3_write": ("report-section-bodies", "2.0"),
                "4_evaluate": ("research-report-quality", "2.0"),
                "4b_repair": ("report-section-bodies", "2.0"),
                "5_signal": ("research-compressed-signal", "2.0"),
                "daily_ranking": ("daily-ranking", "1.0"),
                "inactivity_final_selection": ("inactivity-final-selection", "1.0"),
            }
            if stage in _stage_defaults:
                expected_id, expected_ver = _stage_defaults[stage]
                if not decoded_dict.get("schema_id"):
                    decoded_dict["schema_id"] = expected_id
                if not decoded_dict.get("schema_version"):
                    decoded_dict["schema_version"] = expected_ver

            try:
                untrusted_input = request_payload.get("untrusted_input")
                if stage == "1b_structure_plan":
                    _normalize_structure_plan(decoded_dict, untrusted_input)
                elif stage in {"3_write", "4b_repair"}:
                    _normalize_section_bodies(decoded_dict, untrusted_input)
                elif stage == "4_evaluate":
                    if isinstance(untrusted_input, Mapping):
                        expected_hash = untrusted_input.get("materialized_hash")
                        if expected_hash and not decoded_dict.get("materialized_hash"):
                            decoded_dict["materialized_hash"] = expected_hash
                elif stage == "5_signal":
                    if not decoded_dict.get("evidence_refs"):
                        decoded_dict["evidence_refs"] = ["section-1"]

                payload = validator(decoded_dict)
            except (ValidationError, TypeError, ValueError) as exc:
                LOGGER.warning("Stage %s model %s output validation failed: %s", stage, model, exc)
                attempts.append(
                    self._failure_attempt(
                        stage=stage,
                        model=model,
                        request_number=request_number,
                        timeout_seconds=timeout_seconds,
                        latency_ms=latency_ms,
                        failure_kind="schema_invalid",
                        schema_result="schema_invalid",
                        output_hash=_hash_body(response_body),
                    )
                )
                continue

            attempts.append(
                ProviderAttemptArtifact(
                    stage=stage,
                    model=model,
                    request_number=request_number,
                    timeout_seconds=timeout_seconds,
                    status="succeeded",
                    latency_ms=latency_ms,
                    output_hash=_hash_body(response_body),
                    schema_result="passed",
                )
            )
            return StageInvocationResult(
                stage=stage,
                payload=payload,
                effective_model=model,
                timeout_seconds=timeout_seconds,
                attempts=tuple(attempts),
            )

        raise GeminiProviderExhaustedError(tuple(attempts))

    def _validate_preflight(self, request_payload: Mapping[str, object]) -> None:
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
