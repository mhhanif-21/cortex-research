"""Integrasi Azure Translator untuk layanan Core."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import urllib.error
import urllib.request
from typing import Sequence
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

DEFAULT_TRANSLATOR_VERSION = "azure-translator-v1"
DEFAULT_TIMEOUT_SECONDS = 15.0
MAX_TIMEOUT_SECONDS = 30.0
MAX_RETRIES = 1
MAX_CACHE_ENTRIES = 2048
AZURE_TRANSLATOR_GLOBAL_HOST = "api.cognitive.microsofttranslator.com"
AZURE_TRANSLATOR_REGIONAL_SUFFIX = ".api.cognitive.microsofttranslator.com"
AZURE_TRANSLATOR_RESOURCE_SUFFIX = ".cognitiveservices.azure.com"

_CACHE: dict[tuple[str, str, str, str], str] = {}


def is_translator_configured() -> bool:
    """Mengembalikan status kelengkapan kredensial Azure Translator."""
    api_key = os.getenv("AZURE_TRANSLATOR_API_KEY", "").strip()
    return bool(api_key and not api_key.startswith("replace-with-"))


def current_translator_version() -> str:
    """Mengembalikan versi translator aktif sebagai bagian kunci cache terjemahan."""

    version = os.getenv("AZURE_TRANSLATOR_VERSION", "").strip()
    return version or DEFAULT_TRANSLATOR_VERSION


def clear_translation_cache() -> None:
    """Mengosongkan cache terjemahan proses untuk kebutuhan pengujian."""

    _CACHE.clear()


def _is_valid_azure_host_label(value: str) -> bool:
    """Memvalidasi satu label DNS pada bentuk endpoint Azure resmi."""

    return re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", value) is not None


def is_allowlisted_translator_endpoint(endpoint: str) -> bool:
    """Memeriksa apakah endpoint merupakan host Azure Translator resmi."""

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
        return _is_valid_azure_host_label(host[: -len(AZURE_TRANSLATOR_REGIONAL_SUFFIX)])
    if host.endswith(AZURE_TRANSLATOR_RESOURCE_SUFFIX):
        return _is_valid_azure_host_label(host[: -len(AZURE_TRANSLATOR_RESOURCE_SUFFIX)])
    return False


def _response_results(parsed: object, expected_count: int) -> list[str | None] | None:
    """Menormalkan payload Azure menjadi daftar terjemahan atau None bila tidak valid."""

    if not isinstance(parsed, list) or len(parsed) != expected_count:
        return None
    results: list[str | None] = []
    for item in parsed:
        translated = None
        if isinstance(item, dict):
            translations = item.get("translations")
            if isinstance(translations, list) and translations:
                first = translations[0]
                if isinstance(first, dict) and isinstance(first.get("text"), str):
                    text = first["text"].strip()
                    if text:
                        translated = text
        results.append(translated)
    return results


def translate_abstracts_sync(
    texts: Sequence[str],
    *,
    source_lang: str = "en",
    target_lang: str = "id",
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    translator_version: str | None = None,
) -> list[str | None]:
    """Menerjemahkan batch teks via Azure Translator dengan guard allowlist, timeout, dan retry.

    Selalu gagal lembut dengan mengembalikan None per item tanpa melempar exception.
    """
    if not texts:
        return []
    if timeout_seconds <= 0:
        raise ValueError("translator timeout must be positive")
    bounded_timeout = min(float(timeout_seconds), MAX_TIMEOUT_SECONDS)

    api_key = os.getenv("AZURE_TRANSLATOR_API_KEY", "").strip()
    if not api_key or api_key.startswith("replace-with-"):
        logger.debug("Azure Translator API key not configured; skipping translation")
        return [None] * len(texts)

    endpoint = os.getenv("AZURE_TRANSLATOR_ENDPOINT", "https://api.cognitive.microsofttranslator.com/").strip()
    if not is_allowlisted_translator_endpoint(endpoint):
        logger.warning("Azure Translator endpoint is not allowlisted; skipping translation")
        return [None] * len(texts)

    region = os.getenv("AZURE_TRANSLATOR_REGION", "").strip()
    version = (translator_version or current_translator_version()).strip() or DEFAULT_TRANSLATOR_VERSION
    endpoint_base = endpoint.rstrip("/")
    url = f"{endpoint_base}/translate?api-version=3.0&from={source_lang}&to={target_lang}"

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Ocp-Apim-Subscription-Key": api_key,
        "X-Cortex-Translator-Version": version,
    }
    if region and region.lower() != "global":
        headers["Ocp-Apim-Subscription-Region"] = region

    data = json.dumps([{"Text": t} for t in texts]).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")

    for attempt in range(MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=bounded_timeout) as resp:
                if resp.status != 200:
                    if _is_retryable_status(resp.status) and attempt < MAX_RETRIES:
                        continue
                    logger.warning("Azure Translator returned status %s", resp.status)
                    return [None] * len(texts)
                parsed = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if _is_retryable_status(exc.code) and attempt < MAX_RETRIES:
                continue
            logger.warning("Azure Translator returned HTTP %s", exc.code)
            return [None] * len(texts)
        except Exception as exc:
            logger.warning("Azure Translator request failed: %s", exc)
            return [None] * len(texts)

        results = _response_results(parsed, len(texts))
        if results is None:
            logger.warning("Azure Translator returned unexpected payload shape")
            return [None] * len(texts)
        return results
    return [None] * len(texts)


def _is_retryable_status(status: object) -> bool:
    """Menentukan status HTTP sementara yang layak dicoba ulang terbatas."""

    return isinstance(status, int) and (status in {408, 504} or 500 <= status <= 599)


async def translate_abstracts(
    texts: Sequence[str],
    *,
    source_lang: str = "en",
    target_lang: str = "id",
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    translator_version: str | None = None,
) -> list[str | None]:
    """Menerjemahkan batch teks dengan cache berdasarkan hash sumber dan versi translator."""

    if not texts:
        return []
    version = (translator_version or current_translator_version()).strip() or DEFAULT_TRANSLATOR_VERSION
    keys = [
        (hashlib.sha256(text.encode("utf-8")).hexdigest(), source_lang, target_lang, version)
        for text in texts
    ]
    results: list[str | None] = [_CACHE.get(key) for key in keys]
    missing = [index for index, value in enumerate(results) if value is None]
    if missing:
        fresh = await asyncio.to_thread(
            translate_abstracts_sync,
            [texts[index] for index in missing],
            source_lang=source_lang,
            target_lang=target_lang,
            timeout_seconds=timeout_seconds,
            translator_version=version,
        )
        if len(_CACHE) + len(missing) > MAX_CACHE_ENTRIES:
            _CACHE.clear()
        for index, value in zip(missing, fresh):
            results[index] = value
            if value:
                _CACHE[keys[index]] = value
    return results
