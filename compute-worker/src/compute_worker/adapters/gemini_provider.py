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
from compute_worker.adapters.gemini_response_schemas import (
    CANDIDATE_FILTER_RESPONSE_SCHEMA,
    PLAN_RESPONSE_SCHEMA,
    QUALITY_RESPONSE_SCHEMA,
    REPORT_DRAFT_RESPONSE_SCHEMA,
    RESPONSE_SCHEMAS,
    SEARCH_KEYWORD_RESPONSE_SCHEMA,
    SIGNAL_RESPONSE_SCHEMA,
    TRADEOFF_RESPONSE_SCHEMA,
    _array_schema,
    _object_schema,
    _stage_schema,
    response_schema_for,
)


GEMINI_HOST = "generativelanguage.googleapis.com"
DEFAULT_MODEL = "gemini-2.0-flash"
DEFAULT_TIMEOUT_SECONDS = 30.0
# The orchestrator owns retry budget and lineage.  The adapter performs one
# provider attempt per generate() invocation.
MAX_PROVIDER_ATTEMPTS = 1
RETRYABLE_HTTP_STATUS = frozenset({408, 429, 500, 502, 503, 504})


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
        if os.getenv("TERMINAL_LIVE_GEMINI_APPROVED", "").strip().lower() != "yes":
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
                    headers={"x-goog-api-key": self._api_key},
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
