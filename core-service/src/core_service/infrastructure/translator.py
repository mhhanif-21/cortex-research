"""Azure Translator integration for Core Service."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import urllib.request
from typing import Sequence

logger = logging.getLogger(__name__)


def is_translator_configured() -> bool:
    api_key = os.getenv("AZURE_TRANSLATOR_API_KEY", "").strip()
    return bool(api_key and not api_key.startswith("replace-with-"))


def translate_abstracts_sync(
    texts: Sequence[str],
    *,
    source_lang: str = "en",
    target_lang: str = "id",
    timeout_seconds: float = 15.0,
) -> list[str | None]:
    """Translate a batch of text strings from source to target language via Azure Translator.

    Returns a list of translated strings (or None for failures), corresponding 1:1 to texts.
    Never raises an exception — fails soft and returns None for untranslated items.
    """
    if not texts:
        return []

    api_key = os.getenv("AZURE_TRANSLATOR_API_KEY", "").strip()
    if not api_key or api_key.startswith("replace-with-"):
        logger.debug("Azure Translator API key not configured; skipping translation")
        return [None] * len(texts)

    endpoint = os.getenv("AZURE_TRANSLATOR_ENDPOINT", "https://api.cognitive.microsofttranslator.com/").strip()
    region = os.getenv("AZURE_TRANSLATOR_REGION", "").strip()

    endpoint_base = endpoint.rstrip("/")
    url = f"{endpoint_base}/translate?api-version=3.0&from={source_lang}&to={target_lang}"

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Ocp-Apim-Subscription-Key": api_key,
    }
    if region and region.lower() != "global":
        headers["Ocp-Apim-Subscription-Region"] = region

    body = [{"Text": t} for t in texts]
    data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            if resp.status != 200:
                logger.warning("Azure Translator returned status %s", resp.status)
                return [None] * len(texts)
            raw = resp.read().decode("utf-8")
            parsed = json.loads(raw)
            if not isinstance(parsed, list) or len(parsed) != len(texts):
                logger.warning("Azure Translator returned unexpected payload shape")
                return [None] * len(texts)

            results: list[str | None] = []
            for item in parsed:
                translated = None
                if isinstance(item, dict):
                    translations = item.get("translations")
                    if isinstance(translations, list) and translations:
                        first = translations[0]
                        if isinstance(first, dict) and isinstance(first.get("text"), str):
                            t_text = first["text"].strip()
                            if t_text:
                                translated = t_text
                results.append(translated)
            return results
    except Exception as exc:
        logger.warning("Azure Translator request failed: %s", exc)
        return [None] * len(texts)


async def translate_abstracts(
    texts: Sequence[str],
    *,
    source_lang: str = "en",
    target_lang: str = "id",
    timeout_seconds: float = 15.0,
) -> list[str | None]:
    return await asyncio.to_thread(
        translate_abstracts_sync,
        texts,
        source_lang=source_lang,
        target_lang=target_lang,
        timeout_seconds=timeout_seconds,
    )
