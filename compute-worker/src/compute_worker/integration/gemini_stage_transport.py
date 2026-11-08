"""Transport HTTP untuk klien tahap Gemini v2 yang terisolasi."""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import Any

import httpx

from contracts.report_pipeline_v2 import (
    ContentPlanOutput,
    QualityResultOutput,
    ResearchSignalOutput,
    SectionBodiesOutput,
    StructurePlanOutput,
)
from compute_worker.service.gemini_stage_fallback import (
    GEMINI_MODEL_FALLBACK_SEQUENCE,
    GeminiStageResponse,
)
from compute_worker.service.report_formats.schema_registry import (
    response_schema_for_format,
)
from compute_worker.domain.daily_discovery import DailyRankingOutput
from compute_worker.domain.inactivity_generation import InactivitySelectionOutput
from contracts.format_studio import STUDIO_OUTPUT_MODELS


GEMINI_HOST = "generativelanguage.googleapis.com"
DEFAULT_GEMINI_TIMEOUT_SECONDS = 60.0
_MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:-]+$")

_V2_OUTPUT_MODELS: dict[str, type[Any]] = {
    **STUDIO_OUTPUT_MODELS,
    "daily-ranking@1.0": DailyRankingOutput,
    "inactivity-final-selection@1.0": InactivitySelectionOutput,
    "research-content-plan@2.0": ContentPlanOutput,
    "research-structure-plan@2.0": StructurePlanOutput,
    "report-section-bodies@2.0": SectionBodiesOutput,
    "research-report-quality@2.0": QualityResultOutput,
    "research-compressed-signal@2.0": ResearchSignalOutput,
}


def _studio_thinking_level(schema_id: str) -> str:
    """Memilih kedalaman penalaran Studio: ringan untuk chat, tinggi untuk audit, menengah untuk tahap lain."""

    if schema_id.startswith("format-studio-dialogue@"):
        return "low"
    if schema_id.startswith("format-studio-section-review@"):
        return "high"
    return "medium"


def _safe_endpoint(model: str) -> str:
    """Build only the official HTTPS Gemini endpoint for one model."""

    if not _MODEL_PATTERN.fullmatch(model.strip()):
        raise ValueError("Gemini model identifier is invalid")
    return f"https://{GEMINI_HOST}/v1beta/models/{model}:generateContent"


def _gemini_schema(node: Mapping[str, Any], definitions: Mapping[str, Any]) -> dict[str, Any]:
    """Convert a Pydantic JSON schema to Gemini's uppercase schema dialect."""

    if "$ref" in node:
        reference = str(node["$ref"]).rsplit("/", 1)[-1]
        definition = definitions.get(reference)
        if not isinstance(definition, Mapping):
            raise ValueError("unresolved v2 response schema reference")
        return _gemini_schema(definition, definitions)

    any_of = node.get("anyOf")
    if isinstance(any_of, list):
        non_null = [item for item in any_of if isinstance(item, Mapping) and item.get("type") != "null"]
        if len(non_null) == 1:
            converted = _gemini_schema(non_null[0], definitions)
            converted["nullable"] = True
            return converted

    raw_type = node.get("type")
    type_map = {
        "object": "OBJECT",
        "array": "ARRAY",
        "string": "STRING",
        "integer": "INTEGER",
        "number": "NUMBER",
        "boolean": "BOOLEAN",
    }
    converted: dict[str, Any] = {"type": type_map.get(str(raw_type), "STRING")}
    if isinstance(node.get("description"), str):
        converted["description"] = node["description"]

    enum = node.get("enum")
    if isinstance(enum, list):
        converted["enum"] = list(enum)
    elif "const" in node and node["const"] is not None:
        converted["enum"] = [str(node["const"])]
    properties = node.get("properties")
    if isinstance(properties, Mapping):
        converted["properties"] = {
            str(name): _gemini_schema(value, definitions)
            for name, value in properties.items()
            if isinstance(value, Mapping)
        }
    required = node.get("required")
    if isinstance(required, list) and required:
        converted["required"] = [str(value) for value in required]
    items = node.get("items")
    if isinstance(items, Mapping):
        converted["items"] = _gemini_schema(items, definitions)
    return converted


def response_schema_for_v2(schema_id: str) -> dict[str, Any] | None:
    """Return a defensive provider response schema for one v2 stage."""

    model = _V2_OUTPUT_MODELS.get(schema_id)
    if model is None:
        return response_schema_for_format(schema_id)
    raw = model.model_json_schema()
    definitions = raw.get("$defs", {})
    if not isinstance(definitions, Mapping):
        definitions = {}
    return deepcopy(_gemini_schema(raw, definitions))


class GeminiStageHttpTransport:
    """Call the official Gemini REST envelope for one injected stage request."""

    def __init__(
        self,
        *,
        api_key: str,
        client_factory: Callable[..., httpx.AsyncClient] | None = None,
    ) -> None:
        """Mengikat api_key, client_factory untuk operasi GeminiStageHttpTransport."""
        self._api_key = api_key.strip()
        self._custom_factory = client_factory is not None
        self._client_factory = client_factory or httpx.AsyncClient
        self._shared_client: httpx.AsyncClient | None = None
        self._shared_loop: asyncio.AbstractEventLoop | None = None
        self.last_error_details: dict[str, object] = {}

    def _get_shared_client(self) -> httpx.AsyncClient:
        """Mempertahankan koneksi keep-alive per event loop pada panggilan model berturut-turut."""
        loop = asyncio.get_running_loop()
        if self._shared_client is None or self._shared_client.is_closed or self._shared_loop is not loop:
            self._shared_client = self._client_factory(timeout=DEFAULT_GEMINI_TIMEOUT_SECONDS)
            self._shared_loop = loop
        return self._shared_client

    async def __call__(
        self,
        model: str,
        request_payload: Mapping[str, object],
        timeout_seconds: float,
    ) -> GeminiStageResponse:
        """Send one JSON request and return only the normalized provider envelope."""

        trusted_prompt = request_payload.get("trusted_prompt")
        untrusted_input = request_payload.get("untrusted_input")
        if not isinstance(trusted_prompt, Mapping) or not isinstance(untrusted_input, Mapping):
            raise ValueError("v2 stage request envelope is invalid")
        system_instruction = trusted_prompt.get("system_instruction")
        schema_id = trusted_prompt.get("output_schema_id")
        if not isinstance(system_instruction, str) or not isinstance(schema_id, str):
            raise ValueError("v2 trusted prompt metadata is invalid")

        generation_config: dict[str, object] = {
            "responseMimeType": "application/json",
            "temperature": 0.0,
        }
        if schema_id in STUDIO_OUTPUT_MODELS:
            # Gemini 3 dioptimalkan pada temperature 1.0; kedalaman penalaran diatur lewat thinkingLevel per peran.
            generation_config.update(temperature=1.0, thinkingConfig={"thinkingLevel": _studio_thinking_level(schema_id)})
        response_schema = response_schema_for_v2(schema_id)
        if response_schema is not None:
            generation_config["responseSchema"] = response_schema
        provider_payload = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": _untrusted_user_text(untrusted_input)
                        }
                    ],
                }
            ],
            "generationConfig": generation_config,
        }
        endpoint = _safe_endpoint(model)
        try:
            if self._custom_factory:
                async with self._client_factory(timeout=timeout_seconds) as client:
                    response = await client.post(
                        endpoint,
                        headers={"x-goog-api-key": self._api_key},
                        json=provider_payload,
                    )
            else:
                client = self._get_shared_client()
                response = await client.post(
                    endpoint,
                    headers={"x-goog-api-key": self._api_key},
                    json=provider_payload,
                    timeout=timeout_seconds,
                )
        except httpx.TimeoutException as exc:
            # The fallback client intentionally treats the built-in timeout as
            # fallback-eligible while network errors remain direct failures.
            raise TimeoutError("Gemini stage request timed out") from exc

        body, finish_reason = _extract_response_text(response)
        self.last_error_details = safe_provider_limits(response)
        return GeminiStageResponse(
            status_code=response.status_code,
            body=body,
            finish_reason=finish_reason,
        )


def _untrusted_user_text(untrusted_input: Mapping[str, object]) -> str:
    """Kirim teks prompt mentah untuk format laporan, JSON untuk stage v2."""

    prompt_text = untrusted_input.get("prompt_text")
    if isinstance(prompt_text, str):
        return prompt_text
    return json.dumps(
        dict(untrusted_input), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def safe_provider_limits(response: httpx.Response) -> dict[str, object]:
    """Mengambil hanya identitas quota dan jeda retry tanpa menyimpan pesan atau identitas proyek."""
    if response.status_code != 429:
        return {}
    result: dict[str, object] = {"status_code": 429, "quota_ids": []}
    try:
        details = response.json().get("error", {}).get("details", [])
        for detail in details:
            delay = detail.get("retryDelay")
            if isinstance(delay, str) and re.fullmatch(r"\d+(?:\.\d+)?s", delay):
                result["retry_after_seconds"] = min(86400.0, float(delay[:-1]))
            for violation in detail.get("violations", []):
                identifier = violation.get("quotaId")
                if isinstance(identifier, str) and re.fullmatch(r"[A-Za-z0-9_.:/-]{1,200}", identifier):
                    result["quota_ids"].append(identifier)
    except (AttributeError, TypeError, ValueError):
        return {"status_code": 429, "quota_ids": []}
    return result


def configured_gemini_stage_transport() -> GeminiStageHttpTransport:
    """Construct the production transport without exposing the key in logs."""

    return GeminiStageHttpTransport(api_key=os.getenv("GEMINI_API_KEY", ""))


def configured_gemini_models() -> tuple[str, ...]:
    """Read one owner-approved model or a same-capability Gemini sequence."""

    sequence = os.getenv("GEMINI_MODEL_FALLBACK_SEQUENCE", "")
    raw_models = sequence or os.getenv("GEMINI_MODEL", "")
    models = tuple(item.strip() for item in raw_models.split(",") if item.strip())
    return models or GEMINI_MODEL_FALLBACK_SEQUENCE


def _extract_response_text(response: httpx.Response) -> tuple[str, str | None]:
    """Extract candidate text without logging or persisting the raw response."""

    if response.status_code < 200 or response.status_code >= 300:
        return "", None
    try:
        data = response.json()
        candidate = data["candidates"][0]
        finish_reason = candidate.get("finishReason")
        parts = candidate["content"]["parts"]
        text = parts[0].get("text") if parts else ""
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return "", None
    return (text if isinstance(text, str) else ""), (
        finish_reason if isinstance(finish_reason, str) else None
    )


__all__ = [
    "DEFAULT_GEMINI_TIMEOUT_SECONDS",
    "GEMINI_HOST",
    "GeminiStageHttpTransport",
    "configured_gemini_models",
    "configured_gemini_stage_transport",
    "response_schema_for_v2",
]
