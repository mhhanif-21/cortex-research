"""Bounded Gemini-model fallback for the v2 HTML report pipeline.

This module is deliberately not wired to the legacy report state graph.  It
operates on an injected transport so CI can verify the exact failure policy
without a live provider call or a secret.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import ValidationError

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

_PLAN_STAGES = frozenset({"1a_content_plan", "1b_structure_plan"})
_WRITE_REPAIR_STAGES = frozenset({"3_write", "4b_repair"})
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
        super().__init__(f"Gemini stage failed directly: {failure_kind}")
        self.failure_kind = failure_kind
        self.attempts = attempts


class GeminiProviderExhaustedError(GeminiStageError):
    """Every configured model returned a fallback-eligible failure."""

    def __init__(self, attempts: tuple[ProviderAttemptArtifact, ...]) -> None:
        super().__init__("Gemini stage exhausted the configured fallback sequence")
        self.attempts = attempts


class GeminiProviderBudgetExceededError(GeminiStageError):
    """The shared request budget stopped a call before it was sent."""

    def __init__(self, attempts: tuple[ProviderAttemptArtifact, ...]) -> None:
        super().__init__("Gemini provider request budget is exhausted")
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
        if cap <= 0:
            raise ValueError("provider request cap must be positive")
        self._cap = cap
        self._used = 0

    @property
    def cap(self) -> int:
        return self._cap

    @property
    def used(self) -> int:
        return self._used

    def reserve(self) -> int:
        if self._used >= self._cap:
            raise GeminiProviderBudgetExceededError(())
        self._used += 1
        return self._used


def timeout_for_stage(stage: PipelineStage) -> float:
    """Return the owner-locked timeout or the temporary explicit default."""

    if stage in _PLAN_STAGES:
        return PLAN_TIMEOUT_SECONDS
    if stage in _WRITE_REPAIR_STAGES:
        return WRITE_REPAIR_TIMEOUT_SECONDS
    return DEFAULT_STAGE_TIMEOUT_SECONDS


def _hash_body(body: str) -> str:
    return f"sha256:{hashlib.sha256(body.encode('utf-8')).hexdigest()}"


class GeminiStageFallbackClient:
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

            if stage == "1b_structure_plan":
                decoded_dict.setdefault("heading_policy", "source_english_exact")
                untrusted_input = request_payload.get("untrusted_input")
                findings: list[Mapping[str, Any]] = []
                if isinstance(untrusted_input, Mapping):
                    cp = untrusted_input.get("content_plan")
                    if isinstance(cp, Mapping):
                        kf = cp.get("key_findings")
                        if isinstance(kf, list):
                            findings = [f for f in kf if isinstance(f, Mapping)]
                finding_ids = [str(f["finding_id"]) for f in findings if f.get("finding_id")]

                raw_sections = decoded_dict.get("report_sections")
                if isinstance(raw_sections, list):
                    for sec in raw_sections:
                        if not isinstance(sec, dict):
                            continue
                        sec_kind = sec.get("section_kind")
                        if sec_kind == "container_only":
                            sec["key_point_ids"] = []
                            sec["visual_placements"] = []
                        elif sec_kind == "content_section":
                            current_points = sec.get("key_point_ids")
                            if not current_points:
                                sec_id = sec.get("source_section_id")
                                matched = [
                                    str(f["finding_id"])
                                    for f in findings
                                    if sec_id in f.get("source_section_ids", [])
                                ]
                                sec["key_point_ids"] = (
                                    matched
                                    or (finding_ids[:1] if finding_ids else ["finding-1"])
                                )
                        if "visual_placements" not in sec or sec["visual_placements"] is None:
                            sec["visual_placements"] = []

            try:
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

    @staticmethod
    def _latency_ms(started: float) -> int:
        return max(0, int((time.monotonic() - started) * 1000))

    @staticmethod
    def _exception_failure_kind(exc: GeminiStageError) -> str:
        # Specialised transport exceptions have already been caught as a
        # direct condition; this conservative mapping avoids raw exception text.
        if isinstance(exc, GeminiCredentialError):
            return "credential_unavailable"
        if isinstance(exc, GeminiApprovalError):
            return "approval_denied"
        if isinstance(exc, GeminiInputTooLargeError):
            return "input_too_large"
        return "configuration_error"

    @staticmethod
    def _failure_attempt(
        *,
        stage: PipelineStage,
        model: str,
        request_number: int,
        timeout_seconds: float,
        latency_ms: int,
        failure_kind: str,
        schema_result: str,
        http_status: int | None = None,
        output_hash: str | None = None,
    ) -> ProviderAttemptArtifact:
        fallback_eligible = failure_kind in {
            "timeout",
            "http_408",
            "http_429",
            "http_5xx",
            "invalid_json",
            "schema_invalid",
            "truncated_output",
        }
        return ProviderAttemptArtifact(
            stage=stage,
            model=model,
            request_number=request_number,
            timeout_seconds=timeout_seconds,
            status="fallback_eligible_failure" if fallback_eligible else "fatal_failure",
            failure_kind=failure_kind,
            http_status=http_status,
            latency_ms=latency_ms,
            output_hash=output_hash,
            schema_result=schema_result,
        )

    def _classify_http_response(
        self,
        *,
        stage: PipelineStage,
        model: str,
        request_number: int,
        timeout_seconds: float,
        latency_ms: int,
        response: GeminiStageResponse,
    ) -> ProviderAttemptArtifact | None:
        finish_reason = (response.finish_reason or "").strip().casefold()
        if response.status_code == 408:
            failure_kind = "http_408"
        elif response.status_code == 429:
            failure_kind = "http_429"
        elif 500 <= response.status_code <= 599:
            failure_kind = "http_5xx"
        elif response.status_code in (401, 403):
            failure_kind = "credential_unavailable" if response.status_code == 401 else "approval_denied"
        elif not 200 <= response.status_code <= 299:
            failure_kind = "model_unavailable" if response.status_code == 404 else "provider_http_error"
        elif finish_reason and finish_reason not in _STOP_FINISH_REASONS:
            failure_kind = "truncated_output"
        else:
            return None
        return self._failure_attempt(
            stage=stage,
            model=model,
            request_number=request_number,
            timeout_seconds=timeout_seconds,
            latency_ms=latency_ms,
            failure_kind=failure_kind,
            http_status=response.status_code,
            output_hash=_hash_body(response.body) if response.body else None,
            schema_result="truncated" if failure_kind == "truncated_output" else "not_attempted",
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
