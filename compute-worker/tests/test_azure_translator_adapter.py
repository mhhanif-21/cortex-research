"""Deterministic Azure Translator adapter tests with no live provider access."""

import json
from urllib.error import HTTPError

import pytest

from compute_worker.domain.translation import (
    TranslationBatchItem,
    TranslationQuotaError,
    TranslationMalformedDataError,
)
from compute_worker.integration.azure_translator_adapter import (
    AzureTranslatorAdapter,
    is_allowlisted_azure_translator_endpoint,
)


class Response:
    """Minimal urlopen response fixture containing only synthetic data."""

    status = 200

    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def item(index: int) -> TranslationBatchItem:
    """Build a bounded source item without credentials or protected data."""

    return TranslationBatchItem(
        arxiv_id=f"2608.0000{index}",
        revision="v1",
        title=f"Paper {index}",
        abstract_en=f"English abstract {index}.",
        source_url=f"https://arxiv.org/abs/2608.0000{index}v1",
        source_hash=f"hash-{index}",
    )


def payload_for(items: list[TranslationBatchItem]) -> list[dict]:
    """Build the provider response shape expected by IC-TRANS-001."""

    return [
        {"translations": [{"text": f"Abstrak Indonesia {source.arxiv_id}", "to": "id"}]}
        for source in items
    ]


def adapter(opener, **kwargs) -> AzureTranslatorAdapter:
    """Create a bounded adapter with a synthetic endpoint and key."""

    return AzureTranslatorAdapter(
        endpoint="https://api.cognitive.microsofttranslator.com/",
        api_key="synthetic-secret-not-logged",
        opener=opener,
        sleeper=lambda delay: None,
        jitter=lambda low, high: 0,
        **kwargs,
    )


@pytest.mark.asyncio
async def test_translates_batch_and_keeps_english_canonical():
    items = [item(1), item(2)]
    seen = []

    def opener(request, timeout):
        seen.append((request.full_url, json.loads(request.data.decode("utf-8")), timeout))
        return Response(payload_for(items))

    result = await adapter(opener).translate_batch(items)

    assert result.translated_count == 2
    assert result.unavailable_count == 0
    assert result.request_count == 1
    assert result.retry_count == 0
    assert result.raw_payload_printed is False
    assert result.secret_values_printed is False
    assert result.items[0].abstract_en == "English abstract 1."
    assert result.items[0].abstract_id == "Abstrak Indonesia 2608.00001"
    assert "api-version=3.0" in seen[0][0]
    assert all(entry["Text"].startswith("English abstract") for entry in seen[0][1])
    assert "synthetic-secret" not in seen[0][0]
    assert seen[0][2] == 15.0


@pytest.mark.asyncio
async def test_timeout_retries_once_and_reports_redacted_success():
    items = [item(1)]
    calls = 0

    def opener(request, timeout):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TimeoutError()
        return Response(payload_for(items))

    result = await adapter(opener).translate_batch(items)

    assert calls == 2
    assert result.retry_count == 1
    assert result.translated_count == 1


@pytest.mark.asyncio
async def test_quota_failure_fails_closed_without_retry():
    calls = 0

    def opener(request, timeout):
        nonlocal calls
        calls += 1
        raise HTTPError(request.full_url, 429, "quota", {}, None)

    with pytest.raises(TranslationQuotaError):
        await adapter(opener).translate_batch([item(1)])

    assert calls == 1


@pytest.mark.asyncio
async def test_transient_upstream_failure_retries_once():
    items = [item(1)]
    calls = 0

    def opener(request, timeout):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise HTTPError(request.full_url, 503, "upstream", {}, None)
        return Response(payload_for(items))

    result = await adapter(opener).translate_batch(items)

    assert calls == 2
    assert result.retry_count == 1


@pytest.mark.asyncio
async def test_malformed_item_becomes_degraded_without_mutating_english():
    items = [item(1), item(2)]

    def opener(request, timeout):
        return Response(
            [
                payload_for([items[0]])[0],
                {"translations": []},
            ]
        )

    result = await adapter(opener).translate_batch(items)

    assert result.translated_count == 1
    assert result.unavailable_count == 1
    assert result.items[1].status == "translation_unavailable"
    assert result.items[1].abstract_id is None
    assert result.items[1].abstract_en == "English abstract 2."


@pytest.mark.asyncio
async def test_adapter_rejects_http_endpoint_and_excessive_batch():
    with pytest.raises(ValueError):
        AzureTranslatorAdapter(endpoint="http://api.cognitive.microsofttranslator.com", api_key="key")

    with pytest.raises(TranslationMalformedDataError):
        await adapter(lambda request, timeout: Response([])).translate_batch(
            [item(index) for index in range(11)]
        )


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://api.cognitive.microsofttranslator.com/",
        "https://southeastasia.api.cognitive.microsofttranslator.com/",
        "https://my-translator.cognitiveservices.azure.com/",
    ],
)
def test_allowlist_accepts_official_azure_translator_endpoint_forms(endpoint):
    assert is_allowlisted_azure_translator_endpoint(endpoint)
    AzureTranslatorAdapter(endpoint=endpoint, api_key="synthetic-key")


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://translator.example.test/",
        "https://api.cognitive.microsofttranslator.com.evil.test/",
        "https://evil.api.cognitive.microsofttranslator.com.evil.test/",
        "http://api.cognitive.microsofttranslator.com/",
        "https://user:password@api.cognitive.microsofttranslator.com/",
    ],
)
def test_allowlist_rejects_arbitrary_or_downgraded_endpoint(endpoint):
    assert not is_allowlisted_azure_translator_endpoint(endpoint)
    with pytest.raises(ValueError, match="allowlisted Azure HTTPS"):
        AzureTranslatorAdapter(endpoint=endpoint, api_key="synthetic-key")
