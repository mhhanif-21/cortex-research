"""Adapter fallback translasi batch LLM Gemini untuk abstrak Inggris.

Fallback ini hanya mengirim abstrak asli berbahasa Inggris ke provider LLM dan
mengembalikan terjemahan Indonesia sebagai data presentasi; abstrak kanonik
tidak pernah diubah. Referensi: FR-TRN-003, FR-TRN-008, IC-ML-001.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Awaitable, Callable

import httpx

from compute_worker.domain.translation import (
    TranslationBatchItem,
    TranslationBatchResult,
    TranslationError,
)

GEMINI_HOST = "generativelanguage.googleapis.com"
DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
DEFAULT_TIMEOUT_SECONDS = 60.0
DEFAULT_MAX_CHARACTERS = 20000
DEFAULT_MAX_REQUESTS = 1
TRANSLATOR_VERSION = "gemini-fallback-v1"
MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:-]+$")
FallbackTransport = Callable[[list[str]], Awaitable[list[str]]]

PROMPT_TEMPLATE = (
    "Terjemahkan setiap abstrak ilmiah bahasa Inggris berikut ke Bahasa Indonesia. "
    "Balas hanya JSON array string dengan jumlah dan urutan sama seperti masukan, tanpa penjelasan. "
    "Masukan: {payload}"
)


def _safe_gemini_endpoint(model: str) -> str:
    """Membentuk endpoint HTTPS resmi Gemini untuk satu model yang valid."""

    if not MODEL_PATTERN.fullmatch(model.strip()):
        raise ValueError("Gemini model identifier is invalid")
    return f"https://{GEMINI_HOST}/v1beta/models/{model.strip()}:generateContent"


class LlmFallbackTranslator:
    """Menerjemahkan satu batch abstrak melalui transport LLM yang dapat diinjeksi."""

    def __init__(
        self,
        transport: FallbackTransport,
        *,
        max_characters: int = DEFAULT_MAX_CHARACTERS,
        max_requests: int = DEFAULT_MAX_REQUESTS,
        translator_version: str = TRANSLATOR_VERSION,
    ) -> None:
        if max_characters <= 0 or max_requests < 1:
            raise ValueError("LLM fallback bounds are invalid")
        if not translator_version.strip():
            raise ValueError("translator_version is required")
        self._transport = transport
        self._max_characters = max_characters
        self._max_requests = max_requests
        self._translator_version = translator_version

    @property
    def max_characters(self) -> int:
        """Batas karakter batch yang diizinkan untuk satu panggilan fallback."""

        return self._max_characters

    @property
    def max_requests(self) -> int:
        """Batas jumlah panggilan fallback per eksekusi job translasi."""

        return self._max_requests

    async def translate_batch(self, items: list[TranslationBatchItem]) -> TranslationBatchResult:
        """Menerjemahkan batch abstrak dan memvalidasi pemetaan hasil per item."""

        if not items:
            raise TranslationError(
                "LLM fallback batch is empty",
                retryable=True,
                category="fallback_empty_batch",
            )
        if any(not item.abstract_en.strip() for item in items):
            raise TranslationError(
                "LLM fallback batch contains an empty abstract",
                retryable=True,
                category="fallback_empty_source",
            )
        total_characters = sum(len(item.abstract_en) for item in items)
        if total_characters > self._max_characters:
            raise TranslationError(
                "LLM fallback character budget is exhausted",
                retryable=True,
                category="fallback_cost_guard",
            )
        translations = await self._call_transport([item.abstract_en for item in items])
        if len(translations) != len(items) or any(not text.strip() for text in translations):
            raise TranslationError(
                "LLM fallback response does not match the requested items",
                retryable=True,
                category="fallback_malformed_response",
            )
        translated_items = [
            item.model_copy(
                update={
                    "abstract_id": text.strip(),
                    "status": "llm_fallback",
                    "character_count": len(item.abstract_en),
                    "error_category": None,
                }
            )
            for item, text in zip(items, translations, strict=True)
        ]
        return TranslationBatchResult(
            items=translated_items,
            translator_version=self._translator_version,
            request_count=1,
            retry_count=0,
            total_character_count=total_characters,
        )

    async def _call_transport(self, texts: list[str]) -> list[str]:
        """Memanggil transport dan menormalkan kegagalan provider menjadi error retryable."""

        try:
            result = await self._transport(texts)
        except TranslationError:
            raise
        except Exception as exc:
            raise TranslationError(
                f"LLM translation fallback transport failed: {exc}",
                retryable=True,
                category="fallback_transport_error",
            ) from exc
        if not isinstance(result, list) or any(not isinstance(text, str) for text in result):
            raise TranslationError(
                "LLM translation fallback transport returned an invalid payload",
                retryable=True,
                category="fallback_malformed_response",
            )
        return result


def _gemini_prompt(texts: list[str]) -> str:
    """Menyusun prompt batch yang meminta JSON array terjemahan berurutan."""

    return PROMPT_TEMPLATE.format(payload=json.dumps(texts, ensure_ascii=False))


def _extract_gemini_text(payload: object) -> str:
    """Mengekstrak teks kandidat pertama dari envelope generateContent Gemini."""

    if not isinstance(payload, dict):
        raise TranslationError(
            "Gemini fallback response was not an object",
            retryable=True,
            category="fallback_malformed_response",
        )
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise TranslationError(
            "Gemini fallback response had no candidates",
            retryable=True,
            category="fallback_malformed_response",
        )
    candidate = candidates[0]
    content = candidate.get("content") if isinstance(candidate, dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        raise TranslationError(
            "Gemini fallback response had no content parts",
            retryable=True,
            category="fallback_malformed_response",
        )
    texts = [
        part["text"]
        for part in parts
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    ]
    if not texts:
        raise TranslationError(
            "Gemini fallback response had no text",
            retryable=True,
            category="fallback_malformed_response",
        )
    return "".join(texts)


def gemini_fallback_transport(
    *,
    api_key: str,
    model: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> FallbackTransport:
    """Membangun transport produksi ke endpoint Gemini resmi tanpa mengekspos kunci."""

    endpoint = _safe_gemini_endpoint(model)
    key = api_key.strip()
    if not key or key.startswith("replace-with-"):
        raise ValueError("GEMINI_API_KEY is required for the LLM translation fallback")

    async def transport(texts: list[str]) -> list[str]:
        """Mengirim satu batch abstrak ke Gemini dan mengembalikan JSON array string."""

        provider_payload = {
            "contents": [{"parts": [{"text": _gemini_prompt(texts)}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0},
        }
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                response = await client.post(
                    endpoint,
                    headers={"x-goog-api-key": key},
                    json=provider_payload,
                )
        except httpx.HTTPError as exc:
            raise TranslationError(
                f"Gemini fallback request failed: {exc}",
                retryable=True,
                category="fallback_transport_error",
            ) from exc
        if response.status_code != 200:
            raise TranslationError(
                f"Gemini fallback returned HTTP {response.status_code}",
                retryable=True,
                category="fallback_http_error",
            )
        try:
            envelope = response.json()
        except ValueError as exc:
            raise TranslationError(
                "Gemini fallback response was not valid JSON",
                retryable=True,
                category="fallback_malformed_response",
            ) from exc
        text = _extract_gemini_text(envelope)
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise TranslationError(
                "Gemini fallback text was not a JSON array",
                retryable=True,
                category="fallback_malformed_response",
            ) from exc
        if not isinstance(parsed, list) or any(not isinstance(entry, str) for entry in parsed):
            raise TranslationError(
                "Gemini fallback text was not a JSON string array",
                retryable=True,
                category="fallback_malformed_response",
            )
        return parsed

    return transport


def llm_fallback_from_environment() -> LlmFallbackTranslator | None:
    """Mengembalikan adapter fallback Gemini bila flag fitur dan kunci API aktif."""

    if os.getenv("TRANSLATION_FALLBACK_ENABLED", "").strip().lower() != "true":
        return None
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key.startswith("replace-with-"):
        return None
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    if not model or model.startswith("replace-with-"):
        model = DEFAULT_GEMINI_MODEL
    return LlmFallbackTranslator(transport=gemini_fallback_transport(api_key=api_key, model=model))


__all__ = [
    "LlmFallbackTranslator",
    "gemini_fallback_transport",
    "llm_fallback_from_environment",
]
