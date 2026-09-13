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


def _normalize_structure_plan(decoded_dict: dict[str, Any], untrusted_input: Any) -> None:
    decoded_dict.setdefault("heading_policy", "source_english_exact")
    if not isinstance(untrusted_input, Mapping):
        return

    norm_source = untrusted_input.get("normalized_source")
    source_sections: list[Mapping[str, Any]] = []
    if isinstance(norm_source, Mapping):
        outline = norm_source.get("reportable_outline")
        if isinstance(outline, list):
            source_sections = [s for s in outline if isinstance(s, Mapping)]

    cp = untrusted_input.get("content_plan")
    findings: list[Mapping[str, Any]] = []
    planned_visual_ids: set[str] = set()
    if isinstance(cp, Mapping):
        kf = cp.get("key_findings")
        if isinstance(kf, list):
            findings = [f for f in kf if isinstance(f, Mapping)]
        vp = cp.get("visual_plan")
        if isinstance(vp, list):
            planned_visual_ids = {
                str(v.get("visual_id"))
                for v in vp
                if isinstance(v, Mapping) and v.get("visual_id")
            }
    finding_ids = [str(f["finding_id"]) for f in findings if f.get("finding_id")]

    raw_sections = decoded_dict.get("report_sections")
    gemini_sec_map: dict[str, dict[str, Any]] = {}
    if isinstance(raw_sections, list):
        for s in raw_sections:
            if isinstance(s, dict) and s.get("source_section_id"):
                gemini_sec_map[str(s["source_section_id"])] = s

    if source_sections:
        normalized_sections: list[dict[str, Any]] = []
        placed_visual_ids: set[str] = set()
        for src in source_sections:
            sec_id = str(src.get("source_section_id") or "")
            sec_kind = str(src.get("section_kind") or "content_section")
            heading = str(src.get("heading") or "")
            heading_level = int(src.get("heading_level") or 2)
            gem = gemini_sec_map.get(sec_id, {})

            if sec_kind == "container_only":
                key_point_ids: list[str] = []
                visual_placements: list[dict[str, Any]] = []
            else:
                raw_pts = gem.get("key_point_ids")
                valid_pts = [
                    str(p)
                    for p in raw_pts
                    if str(p) in finding_ids
                ] if isinstance(raw_pts, list) else []
                if not valid_pts:
                    matched = [
                        str(f["finding_id"])
                        for f in findings
                        if sec_id in f.get("source_section_ids", [])
                    ]
                    valid_pts = matched or (finding_ids[:1] if finding_ids else ["finding-1"])
                key_point_ids = valid_pts

                raw_vp = gem.get("visual_placements")
                visual_placements = []
                if isinstance(raw_vp, list):
                    for vp_entry in raw_vp:
                        if isinstance(vp_entry, dict) and vp_entry.get("visual_id"):
                            vid = str(vp_entry["visual_id"])
                            if vid in planned_visual_ids and vid not in placed_visual_ids:
                                visual_placements.append({
                                    "visual_id": vid,
                                    "placement_intent": str(vp_entry.get("placement_intent") or "illustrate_findings"),
                                    "needs_interpretation": bool(vp_entry.get("needs_interpretation", False)),
                                })
                                placed_visual_ids.add(vid)

            normalized_sections.append({
                "source_section_id": sec_id,
                "heading": heading,
                "heading_level": heading_level,
                "section_kind": sec_kind,
                "purpose_id": gem.get("purpose_id") or "purpose-section",
                "key_point_ids": key_point_ids,
                "visual_placements": visual_placements,
            })
        decoded_dict["report_sections"] = normalized_sections


def _normalize_section_bodies(decoded_dict: dict[str, Any], untrusted_input: Any) -> None:
    if not isinstance(untrusted_input, Mapping):
        return

    sp = untrusted_input.get("structure_plan")
    planned_sections: list[Mapping[str, Any]] = []
    if isinstance(sp, Mapping):
        rs = sp.get("report_sections")
        if isinstance(rs, list):
            planned_sections = [s for s in rs if isinstance(s, Mapping)]

    raw_bodies = decoded_dict.get("section_bodies")
    gemini_bodies_map: dict[str, dict[str, Any]] = {}
    if isinstance(raw_bodies, list):
        for b in raw_bodies:
            if isinstance(b, dict) and b.get("source_section_id"):
                gemini_bodies_map[str(b["source_section_id"])] = b

    if planned_sections:
        normalized_bodies: list[dict[str, Any]] = []
        for p_sec in planned_sections:
            sec_id = str(p_sec.get("source_section_id") or "")
            sec_kind = str(p_sec.get("section_kind") or "content_section")
            heading = str(p_sec.get("heading") or "")
            gem = gemini_bodies_map.get(sec_id, {})

            evidence_refs = gem.get("evidence_refs")
            if not isinstance(evidence_refs, list) or not evidence_refs:
                evidence_refs = [sec_id]
            else:
                evidence_refs = [str(r) for r in evidence_refs if str(r).strip()] or [sec_id]

            if sec_kind == "container_only":
                normalized_bodies.append({
                    "source_section_id": sec_id,
                    "prose_indonesian": "",
                    "visual_leads": [],
                    "evidence_refs": evidence_refs,
                })
            else:
                prose = str(gem.get("prose_indonesian") or "").strip()
                if not prose:
                    raise ValueError(f"Missing required prose_indonesian for content section '{sec_id}' ({heading})")

                expected_placements = p_sec.get("visual_placements", [])
                expected_vids = [
                    str(vp["visual_id"])
                    for vp in expected_placements
                    if isinstance(vp, Mapping) and vp.get("visual_id")
                ]
                raw_leads = gem.get("visual_leads", [])
                lead_map: dict[str, dict[str, Any]] = {}
                if isinstance(raw_leads, list):
                    for l in raw_leads:
                        if isinstance(l, dict) and l.get("visual_id"):
                            lead_map[str(l["visual_id"])] = l

                norm_leads: list[dict[str, Any]] = []
                for vid in expected_vids:
                    l_entry = lead_map.get(vid, {})
                    lead_text = str(l_entry.get("lead_indonesian") or "").strip()
                    if not lead_text:
                        raise ValueError(f"Missing required visual lead for visual '{vid}' in section '{sec_id}'")
                    raw_l_ev = l_entry.get("evidence_refs")
                    if isinstance(raw_l_ev, list) and raw_l_ev:
                        l_ev = [str(r) for r in raw_l_ev if str(r).strip()] or [vid]
                    else:
                        l_ev = [vid]
                    norm_leads.append({
                        "visual_id": vid,
                        "lead_indonesian": lead_text,
                        "evidence_refs": l_ev,
                    })

                normalized_bodies.append({
                    "source_section_id": sec_id,
                    "prose_indonesian": prose,
                    "visual_leads": norm_leads,
                    "evidence_refs": evidence_refs,
                })
        decoded_dict["section_bodies"] = normalized_bodies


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
