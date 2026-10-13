"""E2E cache terjemahan Core: kunci memuat hash sumber, bahasa, dan versi translator."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

import pytest

from core_service.infrastructure import translator as translator_module

TRANSLATOR_ENDPOINT = "https://api.cognitive.microsofttranslator.com/"


class _FakeTranslatorHttpResponse:
    """Respons HTTP tiruan minim yang kompatibel dengan context manager urlopen."""

    status = 200

    def __init__(self, payload: Any) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        """Mengembalikan badan respons JSON tiruan untuk diparsing produksi."""

        return self._body

    def __enter__(self) -> "_FakeTranslatorHttpResponse":
        return self

    def __exit__(self, *exc_info: object) -> bool:
        return False


def _install_provider_double(monkeypatch) -> list[urllib.request.Request]:
    """Memasang provider HTTP lokal dan mengembalikan daftar permintaan tercatat."""

    requests: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float | None = None):
        del timeout
        requests.append(request)
        payload = json.loads(request.data.decode("utf-8"))
        translated = [
            {"translations": [{"text": f"[id] {entry['Text']}"}]} for entry in payload
        ]
        return _FakeTranslatorHttpResponse(translated)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("AZURE_TRANSLATOR_API_KEY", "e2e-translator-key")
    monkeypatch.setenv("AZURE_TRANSLATOR_ENDPOINT", TRANSLATOR_ENDPOINT)
    monkeypatch.delenv("AZURE_TRANSLATOR_VERSION", raising=False)
    monkeypatch.delenv("AZURE_TRANSLATOR_REGION", raising=False)
    translator_module.clear_translation_cache()
    return requests


@pytest.mark.asyncio
async def test_identical_request_is_served_from_cache(monkeypatch):
    """Teks, bahasa, dan versi yang sama hanya memanggil provider satu kali."""

    requests = _install_provider_double(monkeypatch)

    first = await translator_module.translate_abstracts(["Alpha abstract"])
    second = await translator_module.translate_abstracts(["Alpha abstract"])

    assert first == ["[id] Alpha abstract"]
    assert second == ["[id] Alpha abstract"]
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_translator_version_change_invalidates_cache(monkeypatch):
    """Perubahan AZURE_TRANSLATOR_VERSION memaksa pengambilan ulang ke provider."""

    requests = _install_provider_double(monkeypatch)

    await translator_module.translate_abstracts(["Alpha abstract"])
    monkeypatch.setenv("AZURE_TRANSLATOR_VERSION", "azure-translator-v2")
    refreshed = await translator_module.translate_abstracts(["Alpha abstract"])

    assert refreshed == ["[id] Alpha abstract"]
    assert len(requests) == 2
    assert translator_module.current_translator_version() == "azure-translator-v2"


@pytest.mark.asyncio
async def test_source_text_change_invalidates_cache(monkeypatch):
    """Teks sumber berbeda menghasilkan hash berbeda sehingga cache tidak dipakai."""

    requests = _install_provider_double(monkeypatch)

    first = await translator_module.translate_abstracts(["Alpha abstract"])
    second = await translator_module.translate_abstracts(["Beta abstract"])

    assert first == ["[id] Alpha abstract"]
    assert second == ["[id] Beta abstract"]
    assert len(requests) == 2
