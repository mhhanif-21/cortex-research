"""Bounded Azure Translator Text adapter for the live path.

Only public English abstracts are sent to Azure. The adapter validates an
allowlisted Azure HTTPS endpoint, limits the batch and character count, retries only approved
transient failures once, and never logs credentials or provider payloads.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import time
from random import uniform
from typing import Callable, Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from compute_worker.domain.translation import (
    TranslationBatchItem,
    TranslationBatchResult,
    TranslationCredentialError,
    TranslationError,
    TranslationMalformedDataError,
    TranslationProviderPort,
    TranslationQuotaError,
    TranslationTimeoutError,
    TranslationUpstreamError,
)


MAX_BATCH_ITEMS = 10
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_RETRIES = 1
MAX_CHARACTERS_PER_RUN = 20000
DEFAULT_MAX_CHARACTERS = MAX_CHARACTERS_PER_RUN
MAX_REQUESTS_PER_RUN = 10
DEFAULT_MAX_REQUESTS = 1
DEFAULT_TRANSLATOR_VERSION = "azure-translator-v1"
AZURE_TRANSLATOR_GLOBAL_HOST = "api.cognitive.microsofttranslator.com"
AZURE_TRANSLATOR_REGIONAL_SUFFIX = ".api.cognitive.microsofttranslator.com"
AZURE_TRANSLATOR_RESOURCE_SUFFIX = ".cognitiveservices.azure.com"


def _is_valid_azure_host_label(value: str) -> bool:
    """Accept one DNS label in an official Azure endpoint form."""

    return re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", value) is not None


def is_allowlisted_azure_translator_endpoint(endpoint: str) -> bool:
    """Return whether an endpoint is an approved Azure Translator host form."""

    try:
        parsed = urlsplit(endpoint)
        port = parsed.port
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or not parsed.hostname or port not in {None, 443}:
        return False
    if parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower().rstrip(".")
    if host == AZURE_TRANSLATOR_GLOBAL_HOST:
        return True
    if host.endswith(AZURE_TRANSLATOR_REGIONAL_SUFFIX):
        region = host[: -len(AZURE_TRANSLATOR_REGIONAL_SUFFIX)]
        return _is_valid_azure_host_label(region)
    if host.endswith(AZURE_TRANSLATOR_RESOURCE_SUFFIX):
        resource = host[: -len(AZURE_TRANSLATOR_RESOURCE_SUFFIX)]
        return _is_valid_azure_host_label(resource)
    return False


class AzureTranslatorAdapter(TranslationProviderPort):
    """Call Azure Translator Text with a bounded `en` to `id` batch.

    Args:
        endpoint: HTTPS Azure Translator endpoint.
        api_key: Server-side Azure subscription key; never rendered.
        region: Optional Azure region header value.
        timeout_seconds: Per-request timeout, capped by the owner script.
        max_retries: Bounded retry count for timeout and 5xx only.
        max_characters: Local fail-closed character budget.
        max_requests: Local request budget; T04 uses one batch request.
        opener: Injectable urlopen-compatible function for deterministic tests.
        sleeper: Injectable sleep function for retry tests.
        jitter: Injectable bounded jitter function for deterministic tests.
    """

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        region: str = "",
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        max_characters: int = DEFAULT_MAX_CHARACTERS,
        max_requests: int = DEFAULT_MAX_REQUESTS,
        translator_version: str = DEFAULT_TRANSLATOR_VERSION,
        opener: Callable | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        jitter: Callable[[float, float], float] = uniform,
    ) -> None:
        if not is_allowlisted_azure_translator_endpoint(endpoint):
            raise ValueError("Azure Translator endpoint must be an allowlisted Azure HTTPS endpoint")
        if not api_key.strip():
            raise ValueError("Azure Translator API key is required")
        if timeout_seconds <= 0 or max_retries < 0 or max_characters <= 0 or max_requests < 1:
            raise ValueError("Azure Translator bounds are invalid")
        if max_retries > 1 or timeout_seconds > DEFAULT_TIMEOUT_SECONDS:
            raise ValueError("Azure Translator bounds exceed the approved T04 limit")
        if max_requests > MAX_REQUESTS_PER_RUN or max_characters > MAX_CHARACTERS_PER_RUN:
            raise ValueError("Azure Translator cost bounds exceed the approved T04 limit")
        if not translator_version.strip():
            raise ValueError("translator_version is required")

        self._url = self._build_translate_url(endpoint)
        self._api_key = api_key
        self._region = region.strip()
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._max_characters = max_characters
        self._max_requests = max_requests
        self._translator_version = translator_version
        self._opener = opener or urlopen
        self._sleep = sleeper
        self._jitter = jitter

    @property
    def max_characters(self) -> int:
        """Batas karakter yang disetujui untuk satu panggilan provider."""

        return self._max_characters

    @property
    def max_requests(self) -> int:
        """Batas jumlah panggilan provider per eksekusi job translasi."""

        return self._max_requests

    async def translate_batch(self, items: list[TranslationBatchItem]) -> TranslationBatchResult:
        """Translate one bounded batch without blocking the event loop."""

        self._validate_items(items)
        return await asyncio.to_thread(self._translate_sync, items)

    def _validate_items(self, items: list[TranslationBatchItem]) -> None:
        """Enforce T04's ten-item and character/call budget before network I/O."""

        if not 1 <= len(items) <= MAX_BATCH_ITEMS:
            raise TranslationMalformedDataError("translation batch must contain 1 to 10 items")
        if any(not item.abstract_en.strip() for item in items):
            raise TranslationMalformedDataError("translation batch contains an empty English abstract")
        total_characters = sum(len(item.abstract_en) for item in items)
        if total_characters > self._max_characters:
            raise TranslationQuotaError("translation character budget is exhausted")

    def _translate_sync(self, items: list[TranslationBatchItem]) -> TranslationBatchResult:
        """Perform bounded JSON I/O and return only validated presentation data."""

        body = [{"Text": item.abstract_en} for item in items]
        retry_count = 0
        last_error: TranslationError | None = None
        for attempt in range(self._max_retries + 1):
            try:
                payload = self._post_json(body)
                return self._parse_response(items, payload, retry_count)
            except TranslationError as exc:
                last_error = exc
                if not exc.retryable or attempt >= self._max_retries:
                    raise
                retry_count += 1
                self._sleep(0.5 + self._jitter(0.0, 0.25))
        assert last_error is not None
        raise last_error

    def _post_json(self, body: list[dict[str, str]]) -> Any:
        """Perform one request and map provider/network failures to typed errors."""

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Ocp-Apim-Subscription-Key": self._api_key,
        }
        if self._region and self._region.lower() != "global":
            headers["Ocp-Apim-Subscription-Region"] = self._region
        request = Request(self._url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        try:
            with self._opener(request, timeout=self._timeout_seconds) as response:
                status = getattr(response, "status", 200)
                raw_payload = response.read()
        except HTTPError as exc:
            if exc.code in {408, 504}:
                raise TranslationTimeoutError() from exc
            if exc.code == 429:
                raise TranslationQuotaError() from exc
            if exc.code in {401, 403}:
                raise TranslationCredentialError() from exc
            if 500 <= exc.code <= 599:
                raise TranslationUpstreamError(f"Azure Translator returned HTTP {exc.code}") from exc
            raise TranslationMalformedDataError(f"Azure Translator rejected the request with HTTP {exc.code}") from exc
        except (TimeoutError, socket.timeout) as exc:
            raise TranslationTimeoutError() from exc
        except URLError as exc:
            if "timeout" in str(exc.reason).lower():
                raise TranslationTimeoutError() from exc
            raise TranslationUpstreamError("Azure Translator connection failed") from exc

        if status == 429:
            raise TranslationQuotaError()
        if status in {408, 504}:
            raise TranslationTimeoutError()
        if status in {401, 403}:
            raise TranslationCredentialError()
        if 500 <= status <= 599:
            raise TranslationUpstreamError(f"Azure Translator returned HTTP {status}")
        if status != 200:
            raise TranslationMalformedDataError(f"Azure Translator returned HTTP {status}")
        try:
            return json.loads(raw_payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TranslationMalformedDataError("Azure Translator response was not valid JSON") from exc

    def _parse_response(
        self,
        items: list[TranslationBatchItem],
        payload: Any,
        retry_count: int,
    ) -> TranslationBatchResult:
        """Validate each translated item while degrading malformed items safely."""

        if not isinstance(payload, list) or len(payload) != len(items):
            raise TranslationMalformedDataError("Azure Translator response item count does not match the request")

        translated_items: list[TranslationBatchItem] = []
        for source, response_item in zip(items, payload, strict=True):
            translated_text = ""
            valid = False
            if isinstance(response_item, dict):
                translations = response_item.get("translations")
                if isinstance(translations, list) and translations:
                    first = translations[0]
                    if isinstance(first, dict) and isinstance(first.get("text"), str):
                        target = str(first.get("to", "id")).lower()
                        translated_text = first["text"].strip()
                        valid = target == "id" and bool(translated_text)
            translated_items.append(
                source.model_copy(
                    update={
                        "abstract_id": translated_text if valid else None,
                        "status": "azure_translate" if valid else "translation_unavailable",
                        "character_count": len(source.abstract_en),
                        "error_category": None if valid else "malformed_response",
                    }
                )
            )

        return TranslationBatchResult(
            items=translated_items,
            translator_version=self._translator_version,
            request_count=1,
            retry_count=retry_count,
            total_character_count=sum(len(item.abstract_en) for item in items),
        )

    @staticmethod
    def _build_translate_url(endpoint: str) -> str:
        """Build the Azure v3 translate URL without exposing credentials in the URL."""

        parsed = urlsplit(endpoint)
        query = urlencode({"api-version": "3.0", "from": "en", "to": "id"})
        path = parsed.path.rstrip("/") + "/translate"
        return urlunsplit((parsed.scheme, parsed.netloc, path, query, ""))


def adapter_from_environment() -> AzureTranslatorAdapter:
    """Build the live adapter from server-side environment configuration."""

    def required(name: str) -> str:
        value = os.getenv(name, "").strip()
        if not value or value.startswith("replace-with-"):
            raise RuntimeError(f"required translation configuration is missing: {name}")
        return value

    def bounded_int(name: str, default: int, minimum: int = 0) -> int:
        raw = os.getenv(name, str(default))
        try:
            value = int(raw)
        except ValueError as exc:
            raise RuntimeError(f"{name} must be an integer") from exc
        if value < minimum:
            raise RuntimeError(f"{name} is below the approved minimum")
        return value

    timeout = bounded_int("AZURE_TRANSLATOR_TIMEOUT_SECONDS", 15, minimum=1)
    retries = bounded_int("AZURE_TRANSLATOR_MAX_RETRIES", 1)
    characters = bounded_int("AZURE_TRANSLATOR_MAX_CHARACTERS_PER_RUN", MAX_CHARACTERS_PER_RUN, minimum=1)
    requests = bounded_int("AZURE_TRANSLATOR_MAX_REQUESTS_PER_RUN", 1, minimum=1)
    return AzureTranslatorAdapter(
        endpoint=required("AZURE_TRANSLATOR_ENDPOINT"),
        api_key=required("AZURE_TRANSLATOR_API_KEY"),
        region=os.getenv("AZURE_TRANSLATOR_REGION", ""),
        timeout_seconds=float(timeout),
        max_retries=retries,
        max_characters=characters,
        max_requests=requests,
        translator_version=os.getenv("AZURE_TRANSLATOR_VERSION", DEFAULT_TRANSLATOR_VERSION),
    )
