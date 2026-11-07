"""Memastikan pilot pengembangan hanya memakai model Flash-Lite yang diminta pengguna."""

import pytest
from contracts.format_studio import StudioReview
from compute_worker.service.format_studio.provider import StudioProvider
from compute_worker.service.gemini_stage_fallback import GeminiStageResponse, GeminiProviderExhaustedError


@pytest.mark.asyncio
async def test_development_uses_only_flash_lite_without_upgrading_on_limit():
    """Limit model pengembangan tidak memicu panggilan model lain yang lebih mahal."""
    models = []

    async def transport(model, payload, timeout):
        """Mengganti batas jaringan dengan penolakan kuota yang terklasifikasi."""
        models.append(model)
        return GeminiStageResponse(status_code=429)

    provider = StudioProvider(transport=transport, api_key="fixture-provider-credential")
    with pytest.raises(GeminiProviderExhaustedError):
        await provider.invoke("studio_evaluate", "Evaluate", {}, StudioReview, "format-studio-review@1.0")
    assert models == ["gemini-3.5-flash-lite"]


def test_quota_diagnostics_exclude_project_dimensions_and_provider_message():
    """Hanya quota ID dan jeda retry yang boleh masuk bukti diagnostik provider."""
    import httpx
    from compute_worker.integration.gemini_stage_transport import safe_provider_limits
    response = httpx.Response(429, json={"error": {"message": "private-provider-message", "details": [
        {"violations": [{"quotaId": "RequestsPerMinute-FreeTier", "quotaDimensions": {"project": "private-project"}}]},
        {"retryDelay": "19s"},
    ]}})
    result = safe_provider_limits(response)
    assert result == {"status_code": 429, "quota_ids": ["RequestsPerMinute-FreeTier"], "retry_after_seconds": 19.0}
    assert "private" not in str(result)
@pytest.mark.asyncio
@pytest.mark.parametrize("schema_id,temperature,thinking", [
    ("format-studio-section-review@3.0", 1.0, {"thinkingLevel": "high"}),
    ("research-content-plan@2.0", 0.0, None),
])
async def test_studio_generation_settings_do_not_change_existing_report_transport(schema_id, temperature, thinking):
    """Parameter penalaran Studio terpasang pada request nyata tanpa mengubah stage laporan existing."""
    import json
    import httpx
    from compute_worker.integration.gemini_stage_transport import GeminiStageHttpTransport

    captured = []

    def respond(request):
        """Merekam payload HTTP terstruktur tanpa memanggil atau menirukan evaluasi kualitas model."""
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})

    def client_factory(**kwargs):
        """Menggunakan adapter HTTP produksi dengan boundary jaringan lokal."""
        return httpx.AsyncClient(transport=httpx.MockTransport(respond), **kwargs)

    transport = GeminiStageHttpTransport(api_key="fixture-provider-credential", client_factory=client_factory)
    await transport("gemini-3.5-flash-lite", {
        "trusted_prompt": {"system_instruction": "Check source", "output_schema_id": schema_id},
        "untrusted_input": {},
    }, 30)
    config = captured[0]["generationConfig"]
    assert config["temperature"] == temperature
    assert config.get("thinkingConfig") == thinking
