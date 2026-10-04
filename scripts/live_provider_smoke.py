"""Run the bounded S5-E05 direct provider smoke without leaking payloads.

This harness is deliberately narrower than the production report pipeline. It
proves that the owner-local development credentials can reach Gemini and
Azure Translator once, while recording only redacted metadata. It does not
persist provider payloads, print prompts/responses, exercise the translation
cache, or replace the future Core/ACA adapter boundary.

Traceability: S5-E05 AC-003/004/006, NFR-REL-004/005, IC-TRANS-001,
LLD-007, LLD-008, and OPS-COST-002.
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen


SYNTHETIC_ABSTRACT = (
    "This synthetic research abstract is used only for a bounded S5-E05 "
    "translation smoke and contains no user or protected data."
)
GEMINI_PROMPT = (
    "Return exactly the word PASS. Do not include an explanation or private "
    "reasoning. This is a synthetic bounded provider smoke test."
)


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value or value.startswith("replace-with-"):
        raise RuntimeError(f"required development configuration is missing: {name}")
    return value


def _flag(name: str, expected: str) -> None:
    actual = os.getenv(name, "").strip().lower()
    if actual != expected:
        raise RuntimeError(f"{name} must be {expected!r} for the live smoke")


def _bounded_integer(name: str, minimum: int = 1) -> int:
    raw_value = os.getenv(name, "")
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc
    if value < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}")
    return value


def _error_category(status_code: int | None) -> str:
    if status_code is None:
        return "network_error"
    if status_code == 401 or status_code == 403:
        return "credential_error"
    if status_code == 408:
        return "timeout"
    if status_code == 429:
        return "quota_or_rate_limit"
    if 500 <= status_code <= 599:
        return "upstream_error"
    return f"http_{status_code}"


def _post_json(url: str, headers: dict[str, str], body: dict[str, Any], timeout: int) -> tuple[int, int, dict[str, Any] | list[Any] | None, str]:
    request = Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urlopen(request, timeout=timeout) as response:
            raw_payload = response.read()
            duration_ms = int((time.perf_counter() - started) * 1000)
            try:
                payload = json.loads(raw_payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                payload = None
            return response.status, duration_ms, payload, "ok"
    except HTTPError as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        return exc.code, duration_ms, None, _error_category(exc.code)
    except (TimeoutError, URLError):
        duration_ms = int((time.perf_counter() - started) * 1000)
        return 0, duration_ms, None, _error_category(None)


def _run_gemini(timeout: int) -> dict[str, Any]:
    api_key = _required("GEMINI_API_KEY")
    model = _required("GEMINI_MODEL")
    model_path = quote(model, safe="")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_path}:generateContent?{urlencode({'key': api_key})}"
    )
    body = {
        "contents": [{"parts": [{"text": GEMINI_PROMPT}]}],
        "generationConfig": {
            "maxOutputTokens": 64,
            "thinkingConfig": {"thinkingLevel": "minimal"},
        },
    }
    status, duration_ms, payload, category = _post_json(
        url,
        {"Content-Type": "application/json"},
        body,
        timeout,
    )

    output_length = 0
    candidate_count = 0
    candidate_keys: list[list[str]] = []
    content_keys: list[list[str]] = []
    part_keys: list[list[str]] = []
    finish_reasons: list[str] = []
    if isinstance(payload, dict):
        candidates = payload.get("candidates")
        if isinstance(candidates, list):
            candidate_count = len(candidates)
            for candidate in candidates:
                if isinstance(candidate, dict):
                    candidate_keys.append(sorted(str(key) for key in candidate.keys()))
                    finish_reason = candidate.get("finishReason")
                    if isinstance(finish_reason, str):
                        finish_reasons.append(finish_reason)
                content = candidate.get("content") if isinstance(candidate, dict) else None
                if isinstance(content, dict):
                    content_keys.append(sorted(str(key) for key in content.keys()))
                parts = content.get("parts") if isinstance(content, dict) else None
                if isinstance(parts, list):
                    part_keys.extend(
                        sorted(str(key) for key in part.keys())
                        for part in parts
                        if isinstance(part, dict)
                    )
                    output_length += sum(
                        len(str(part.get("text", "")))
                        for part in parts
                        if isinstance(part, dict)
                    )

    passed = status == 200 and candidate_count > 0 and output_length > 0
    return {
        "status": "PASS" if passed else "FAIL",
        "http_status": status,
        "provider": "gemini",
        "model": model,
        "duration_ms": duration_ms,
        "call_count": 1,
        "retry_count": 0,
        "candidate_count": candidate_count,
        "output_length": output_length,
        "candidate_keys": candidate_keys,
        "content_keys": content_keys,
        "part_keys": part_keys,
        "finish_reasons": finish_reasons,
        "error_category": None if passed else (category if category != "ok" else "invalid_provider_response"),
    }


def _translator_url(endpoint: str) -> str:
    parsed = urlsplit(endpoint)
    query = urlencode({"api-version": "3.0", "from": "en", "to": "id"})
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/") + "/translate", query, ""))


def _run_translator(timeout: int) -> dict[str, Any]:
    api_key = _required("AZURE_TRANSLATOR_API_KEY")
    endpoint = _required("AZURE_TRANSLATOR_ENDPOINT")
    region = os.getenv("AZURE_TRANSLATOR_REGION", "").strip()
    source_language = os.getenv("AZURE_TRANSLATOR_SOURCE_LANGUAGE", "").strip()
    target_language = os.getenv("AZURE_TRANSLATOR_TARGET_LANGUAGE", "").strip()
    if source_language != "en" or target_language != "id":
        raise RuntimeError("translation smoke requires source en and target id")

    headers = {
        "Content-Type": "application/json",
        "Ocp-Apim-Subscription-Key": api_key,
    }
    if region and region.lower() != "global":
        headers["Ocp-Apim-Subscription-Region"] = region

    status, duration_ms, payload, category = _post_json(
        _translator_url(endpoint),
        headers,
        [{"Text": SYNTHETIC_ABSTRACT}],
        timeout,
    )

    translated_length = 0
    item_count = 0
    if isinstance(payload, list):
        item_count = len(payload)
        for item in payload:
            translations = item.get("translations") if isinstance(item, dict) else None
            if isinstance(translations, list):
                translated_length += sum(
                    len(str(entry.get("text", "")))
                    for entry in translations
                    if isinstance(entry, dict)
                )

    passed = status == 200 and item_count == 1 and translated_length > 0
    return {
        "status": "PASS" if passed else "FAIL",
        "http_status": status,
        "provider": "azure_translator",
        "source_language": source_language,
        "target_language": target_language,
        "source_character_count": len(SYNTHETIC_ABSTRACT),
        "request_count": 1,
        "retry_count": 0,
        "duration_ms": duration_ms,
        "translated_presentation": "available" if passed else "unavailable",
        "cache_outcome": "not_exercised_direct_harness",
        "fallback_outcome": "disabled_by_configuration",
        "translated_output_length": translated_length,
        "error_category": None if passed else category,
    }


def main() -> int:
    try:
        _flag("PROVIDER_MODE", "live")
        _flag("LIVE_PROVIDER_SMOKE_ENABLED", "true")
        _flag("LLM_GENERATION_ENABLED", "true")
        _flag("AZURE_TRANSLATOR_ENABLED", "true")
        _flag("RANKING_PROVIDER_ENABLED", "false")
        _flag("TRANSLATION_FALLBACK_ENABLED", "false")
        _flag("PROVIDER_QUOTA_FAIL_CLOSED", "true")

        character_cap = _bounded_integer("AZURE_TRANSLATOR_MAX_CHARACTERS_PER_RUN")
        request_cap = _bounded_integer("AZURE_TRANSLATOR_MAX_REQUESTS_PER_RUN")
        if character_cap > 5000 or request_cap > 1:
            raise RuntimeError("direct smoke caps exceed the approved E05 bounds")

        timeout = _bounded_integer("AZURE_TRANSLATOR_TIMEOUT_SECONDS")
        if timeout > 15:
            raise RuntimeError("translator timeout exceeds the approved E05 bound")
        if _bounded_integer("AZURE_TRANSLATOR_MAX_RETRIES", minimum=0) > 1:
            raise RuntimeError("translator retries exceed the approved E05 bound")
        _bounded_integer("LLM_MAX_CALLS_PER_RUN")
        _bounded_integer("REPORT_MAX_ATTEMPTS_PER_DAY")
        _bounded_integer("MAX_REPAIR_CYCLES")

        if len(SYNTHETIC_ABSTRACT) > character_cap:
            raise RuntimeError("synthetic abstract exceeds the configured character cap")

        result = {
            "task": "S5-E05",
            "harness": "direct_redacted_smoke_v1",
            "gemini": _run_gemini(timeout),
            "azure_translator": _run_translator(timeout),
            "raw_payload_printed": False,
            "secret_values_printed": False,
            "chain_of_thought_printed": False,
        }
        print(json.dumps(result, sort_keys=True))
        return 0 if all(
            result[provider]["status"] == "PASS"
            for provider in ("gemini", "azure_translator")
        ) else 1
    except RuntimeError as exc:
        print(json.dumps({"task": "S5-E05", "status": "BLOCKED", "reason": str(exc)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
