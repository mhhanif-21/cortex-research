"""HTTPS Gemini adapter for the report-generation capability."""

from __future__ import annotations

import asyncio
from copy import deepcopy
import os
import time
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import httpx

from compute_worker.domain.llm_port import (
    LlmError,
    LlmErrorCode,
    LlmRequest,
    LlmResponse,
    ReportGenerationPort,
)


GEMINI_HOST = "generativelanguage.googleapis.com"
DEFAULT_MODEL = "gemini-2.0-flash"
DEFAULT_TIMEOUT_SECONDS = 30.0
# The orchestrator owns retry budget and lineage.  The adapter performs one
# provider attempt per generate() invocation.
MAX_PROVIDER_ATTEMPTS = 1
RETRYABLE_HTTP_STATUS = frozenset({408, 429, 500, 502, 503, 504})

# Gemini's ``generateContent`` endpoint accepts a provider-side response
# schema in ``generationConfig``.  Keep this schema deliberately small and
# provider-shaped: Pydantic remains the authoritative application validator,
# while Gemini gets the exact field boundary for the plan payload.  Optional
# values are nullable because the canonical contract permits them to be
# absent or null.
PLAN_RESPONSE_SCHEMA: dict[str, object] = {
    "type": "OBJECT",
    "properties": {
        "schema_id": {"type": "STRING", "enum": ["research-plan-output"]},
        "schema_version": {"type": "STRING", "enum": ["1.0"]},
        "problem_statement": {"type": "STRING"},
        "method_or_approach": {"type": "STRING"},
        "sections": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "section_id": {"type": "STRING"},
                    "content_type": {
                        "type": "STRING",
                        "enum": ["text", "list", "table", "figure"],
                    },
                    "content": {"type": "STRING"},
                    "source_heading": {"type": "STRING", "nullable": True},
                    "related_figure_ids": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "evidence_refs": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                },
                "required": ["section_id", "content_type", "content"],
            },
        },
        "other": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "content": {"type": "STRING"},
                    "evidence_refs": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                },
                "required": ["content"],
            },
        },
        "code_link": {"type": "STRING", "nullable": True},
        "signal_plan": {
            "type": "OBJECT",
            "properties": {
                "main_topic": {"type": "STRING"},
                "problem_addressed": {"type": "STRING"},
                "approach": {"type": "STRING"},
                "results": {"type": "STRING"},
                "remaining_gap": {"type": "STRING", "nullable": True},
            },
            "required": [
                "main_topic",
                "problem_addressed",
                "approach",
                "results",
            ],
        },
        "classification_input": {
            "type": "OBJECT",
            "properties": {
                "dimension_1_tags": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                },
                "dimension_2_tags": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                },
                "template_version": {"type": "STRING"},
            },
            "required": [
                "dimension_1_tags",
                "dimension_2_tags",
                "template_version",
            ],
        },
    },
    "required": [
        "schema_id",
        "schema_version",
        "problem_statement",
        "method_or_approach",
        "sections",
        "signal_plan",
        "classification_input",
    ],
}


def _array_schema(item: dict[str, object]) -> dict[str, object]:
    """Build a small Gemini-compatible array schema."""

    return {"type": "ARRAY", "items": item}


def _object_schema(
    properties: dict[str, object], required: list[str]
) -> dict[str, object]:
    """Build a small Gemini-compatible object schema."""

    return {"type": "OBJECT", "properties": properties, "required": required}


def _stage_schema(
    properties: dict[str, object], required: list[str]
) -> dict[str, object]:
    """Add the common schema identity fields to a stage payload schema."""

    return _object_schema(
        {
            "schema_id": {"type": "STRING"},
            "schema_version": {"type": "STRING"},
            **properties,
        },
        ["schema_id", "schema_version", *required],
    )


SEARCH_KEYWORD_RESPONSE_SCHEMA = _stage_schema(
    {
        "broad_keywords": _array_schema({"type": "STRING"}),
        "narrow_keywords": _array_schema({"type": "STRING"}),
        "source_evidence_refs": _array_schema({"type": "STRING"}),
    },
    ["broad_keywords", "narrow_keywords", "source_evidence_refs"],
)

CANDIDATE_FILTER_RESPONSE_SCHEMA = _stage_schema(
    {
        "candidate_id": {"type": "STRING"},
        "status": {
            "type": "STRING",
            "enum": ["accepted", "rejected_irrelevant", "rejected_duplicate"],
        },
        "reason": {"type": "STRING"},
        "evidence_refs": _array_schema({"type": "STRING"}),
    },
    ["candidate_id", "status", "reason", "evidence_refs"],
)

TRADEOFF_RESPONSE_SCHEMA = _stage_schema(
    {
        "candidate_id": {"type": "STRING"},
        "decision_to_continue": {"type": "BOOLEAN"},
        "comparison_basis": {"type": "STRING"},
        "comparison_dimensions": _array_schema(
            _object_schema(
                {
                    "aspect": {"type": "STRING"},
                    "main_paper": {"type": "STRING"},
                    "comparator_paper": {"type": "STRING"},
                    "evidence_refs": _array_schema({"type": "STRING"}),
                },
                ["aspect", "main_paper", "comparator_paper", "evidence_refs"],
            )
        ),
        "other_notes": {"type": "STRING", "nullable": True},
        "evidence_refs": _array_schema({"type": "STRING"}),
    },
    [
        "candidate_id",
        "decision_to_continue",
        "comparison_basis",
        "comparison_dimensions",
        "evidence_refs",
    ],
)

REPORT_DRAFT_RESPONSE_SCHEMA = _stage_schema(
    {
        "markdown_content": {"type": "STRING"},
        "rendered_figure_refs": _array_schema(
            _object_schema(
                {
                    "figure_id": {"type": "STRING"},
                    "display_caption": {"type": "STRING"},
                },
                ["figure_id", "display_caption"],
            )
        ),
        "implementation_ideas": _array_schema(
            _object_schema(
                {
                    "application_context": {
                        "type": "STRING",
                        "enum": ["education", "security", "finance", "research", "other"],
                    },
                    "idea": {"type": "STRING"},
                    "basis_evidence_refs": _array_schema({"type": "STRING"}),
                    "safety_note": {"type": "STRING"},
                },
                ["application_context", "idea", "basis_evidence_refs", "safety_note"],
            )
        ),
        "source_evidence_refs": _array_schema({"type": "STRING"}),
    },
    ["markdown_content"],
)

QUALITY_RESPONSE_SCHEMA = _stage_schema(
    {
        "passed": {"type": "BOOLEAN"},
        "findings": _array_schema(
            _object_schema(
                {
                    "finding_id": {"type": "STRING"},
                    "code": {"type": "STRING"},
                    "severity": {"type": "STRING", "enum": ["error", "warning"]},
                    "category": {"type": "STRING"},
                    "target_path": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                    "required_action": {"type": "STRING"},
                    "repairable": {"type": "BOOLEAN"},
                    "hard_block": {"type": "BOOLEAN"},
                },
                [
                    "finding_id",
                    "severity",
                    "category",
                    "target_path",
                    "reason",
                    "required_action",
                ],
            )
        ),
        "evidence_coverage_status": {
            "type": "STRING",
            "enum": ["complete", "partial", "missing"],
        },
    },
    ["passed", "evidence_coverage_status"],
)

SIGNAL_RESPONSE_SCHEMA = _stage_schema(
    {
        "data": _object_schema(
            {
                "main_topic": {"type": "STRING"},
                "problem_addressed": {"type": "STRING"},
                "approach": {"type": "STRING"},
                "results": {"type": "STRING"},
                "remaining_gap": {"type": "STRING", "nullable": True},
            },
            ["main_topic", "problem_addressed", "approach", "results"],
        ),
        "evidence_refs": _array_schema({"type": "STRING"}),
        "quality": _object_schema(
            {
                "validation_status": {
                    "type": "STRING",
                    "enum": ["passed", "failed", "partial"],
                },
                "grounding_status": {
                    "type": "STRING",
                    "enum": ["passed", "failed", "partial"],
                },
            },
            ["validation_status", "grounding_status"],
        ),
    },
    ["data", "quality"],
)


RESPONSE_SCHEMAS: dict[str, dict[str, object]] = {
    "research-plan-output": PLAN_RESPONSE_SCHEMA,
    "search-keyword-output": SEARCH_KEYWORD_RESPONSE_SCHEMA,
    "candidate-filter-output": CANDIDATE_FILTER_RESPONSE_SCHEMA,
    "tradeoff-output": TRADEOFF_RESPONSE_SCHEMA,
    "report-draft-output": REPORT_DRAFT_RESPONSE_SCHEMA,
    "report-quality-output": QUALITY_RESPONSE_SCHEMA,
    "compressed-signal-output": SIGNAL_RESPONSE_SCHEMA,
}


def response_schema_for(schema_id: str, schema_version: str) -> dict[str, object] | None:
    """Return a defensive provider schema for the requested output contract.

    Every T08 model-produced stage is bound here.  The orchestrator still
    performs the authoritative strict validation after the provider response.
    """

    if schema_version != "1.0":
        return None
    schema = RESPONSE_SCHEMAS.get(schema_id)
    return deepcopy(schema) if schema is not None else None


def _safe_endpoint(model: str) -> str:
    endpoint = f"https://{GEMINI_HOST}/v1beta/models/{model}:generateContent"
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or parsed.hostname != GEMINI_HOST:
        raise ValueError("Gemini endpoint must use the official HTTPS host")
    return endpoint


class GeminiAdapter(ReportGenerationPort):
    """Call only the official Gemini HTTPS endpoint once per invocation."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        client_factory: Optional[Callable[..., httpx.AsyncClient]] = None,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self._api_key = api_key or os.getenv("GEMINI_API_KEY", "").strip()
        self._model = model or os.getenv("GEMINI_MODEL", DEFAULT_MODEL).strip()
        self._timeout = timeout_seconds
        self._client_factory = client_factory or httpx.AsyncClient
        self._sleep = sleep

    @property
    def model_version(self) -> str:
        """Return the exact model identifier used by the provider endpoint."""

        return self._model

    async def generate(self, request: LlmRequest) -> LlmResponse | LlmError:
        if os.getenv("S5A_LIVE_GEMINI_APPROVED", "").strip().lower() != "yes":
            return LlmError.from_code(
                LlmErrorCode.SECURITY_BLOCKED,
                "live Gemini approval is required",
            )
        if not self._api_key:
            return LlmError.from_code(
                LlmErrorCode.UNSUPPORTED_INPUT,
                "GEMINI_API_KEY is not configured",
            )
        if not self._model or any(char.isspace() for char in self._model):
            return LlmError.from_code(
                LlmErrorCode.UNSUPPORTED_INPUT,
                "GEMINI_MODEL is invalid",
            )

        endpoint = _safe_endpoint(self._model)
        generation_config: dict[str, object] = {
            "responseMimeType": "application/json",
            "temperature": 0.0,
        }
        payload = {
            "systemInstruction": {"parts": [{"text": request.system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": request.user_content}]}],
            "generationConfig": generation_config,
        }
        response_schema = response_schema_for(request.schema_id, request.schema_version)
        if response_schema is not None:
            generation_config["responseSchema"] = response_schema
        started = time.monotonic()
        timeout = self._timeout
        if request.context.deadline_at is not None:
            remaining = (request.context.deadline_at - datetime.now(timezone.utc)).total_seconds()
            if remaining <= 0:
                return LlmError.from_code(
                    LlmErrorCode.DEADLINE_EXCEEDED,
                    "report attempt deadline exceeded",
                )
            timeout = min(timeout, remaining)
        try:
            async with self._client_factory(timeout=timeout) as client:
                response = await client.post(
                    endpoint,
                    params={"key": self._api_key},
                    json=payload,
                )
            if response.status_code in RETRYABLE_HTTP_STATUS:
                code = (
                    LlmErrorCode.RATE_LIMITED
                    if response.status_code == 429
                    else LlmErrorCode.UPSTREAM_5XX
                )
                return LlmError.from_code(code, "Gemini returned a retryable upstream response")
            if response.status_code in (401, 403):
                return LlmError.from_code(
                    LlmErrorCode.SECURITY_BLOCKED,
                    "Gemini credential was rejected",
                )
            if response.status_code >= 400:
                return LlmError.from_code(
                    LlmErrorCode.UNKNOWN,
                    "Gemini returned a non-success response",
                )
            try:
                data = response.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
            except (TypeError, KeyError, IndexError, ValueError):
                return LlmError.from_code(
                    LlmErrorCode.VALIDATION_ERROR,
                    "Gemini response did not match the provider envelope",
                )
            if not isinstance(text, str) or not text.strip():
                return LlmError.from_code(
                    LlmErrorCode.VALIDATION_ERROR,
                    "Gemini returned an empty response",
                )
            return LlmResponse.from_text(
                raw_text=text,
                latency_ms=max(0, int((time.monotonic() - started) * 1000)),
                model=self._model,
            )
        except httpx.TimeoutException:
            if request.context.deadline_at is not None and datetime.now(timezone.utc) >= request.context.deadline_at:
                return LlmError.from_code(LlmErrorCode.DEADLINE_EXCEEDED, "report attempt deadline exceeded")
            return LlmError.from_code(LlmErrorCode.TIMEOUT, "Gemini request timed out")
        except httpx.HTTPError:
            return LlmError.from_code(
                LlmErrorCode.UPSTREAM_5XX,
                "Gemini network request failed",
            )


__all__ = [
    "GEMINI_HOST",
    "GeminiAdapter",
    "MAX_PROVIDER_ATTEMPTS",
    "RESPONSE_SCHEMAS",
    "response_schema_for",
]
