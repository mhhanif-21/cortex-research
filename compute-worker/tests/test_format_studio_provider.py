"""Memastikan rute model per agent, fallback bertingkat dan parameter generasi Studio."""

import json
import pytest
from contracts.format_studio import DialogueDecision, StudioBatchWriteOutput, StudioReview
from compute_worker.service.format_studio.provider import (
    CHAT_MODELS, HEAVY_MODELS, StudioProvider, production_provider,
)
from compute_worker.service.gemini_stage_fallback import GeminiStageResponse, GeminiProviderExhaustedError

BODIES = {"format-studio-review@1.0": {"findings": [], "assessment": "Grounded"},
          "format-studio-dialogue@1.0": {"intent": "discuss", "reply": "Halo", "example_feedback": []}}


def recording_transport(models, statuses):
    """Merekam urutan model dan membalas sesuai status per model tanpa jaringan nyata."""
    async def transport(model, payload, timeout):
        """Mengembalikan kegagalan terklasifikasi atau keluaran valid sesuai schema tahap."""
        models.append(model)
        if statuses.get(model, 200) != 200:
            return GeminiStageResponse(status_code=statuses[model])
        body = BODIES[payload["trusted_prompt"]["output_schema_id"]]
        return GeminiStageResponse(status_code=200, body=json.dumps(body), finish_reason="STOP")
    return transport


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
    ("format-studio-dialogue@1.0", 1.0, {"thinkingLevel": "low"}),
    ("format-studio-batch-write@1.0", 1.0, {"thinkingLevel": "medium"}),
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


@pytest.mark.asyncio
async def test_chat_stage_is_pinned_to_flash_lite_even_when_heavy_route_is_configured():
    """Agent chat hanya memanggil Flash-Lite dan tidak naik ke model berat saat Lite terkena limit."""
    models = []
    provider = StudioProvider(transport=recording_transport(models, {model: 429 for model in HEAVY_MODELS}),
                              api_key="fixture-provider-credential", models=HEAVY_MODELS)
    with pytest.raises(GeminiProviderExhaustedError):
        await provider.invoke("studio_chat", "Chat", {}, DialogueDecision, "format-studio-dialogue@1.0")
    assert models == ["gemini-3.5-flash-lite"] and CHAT_MODELS == ("gemini-3.5-flash-lite",)


@pytest.mark.asyncio
async def test_heavy_stage_uses_models_in_order_38_36_then_flash_lite():
    """Tahap berat memulai dari 3.8, lalu 3.6 dan terakhir 3.5 Flash-Lite ketika setiap model gagal."""
    models = []
    provider = StudioProvider(transport=recording_transport(models, {model: 429 for model in HEAVY_MODELS}),
                              api_key="fixture-provider-credential", models=HEAVY_MODELS)
    with pytest.raises(GeminiProviderExhaustedError):
        await provider.invoke("studio_write", "Write", {}, StudioBatchWriteOutput, "format-studio-batch-write@1.0")
    assert models == ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]


@pytest.mark.asyncio
async def test_heavy_fallback_cools_down_failed_model_without_affecting_chat_route():
    """Model berat yang terkena limit dilewati pada panggilan berikutnya, sedangkan chat tetap memakai Lite."""
    models = []
    provider = StudioProvider(transport=recording_transport(models, {"gemini-3.8-flash": 429}),
                              api_key="fixture-provider-credential", models=HEAVY_MODELS)
    await provider.invoke("studio_evaluate", "Evaluate", {}, StudioReview, "format-studio-review@1.0")
    await provider.invoke("studio_evaluate", "Evaluate", {}, StudioReview, "format-studio-review@1.0")
    await provider.invoke("studio_chat", "Chat", {}, DialogueDecision, "format-studio-dialogue@1.0")
    assert models == ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]


def test_invalid_or_empty_routes_are_rejected():
    """Menolak rute kosong dan tujuan model di luar daftar Studio yang didukung."""
    for changes in ({"models": ()}, {"chat_models": ()}, {"chat_models": ("gemini-9-ultra",)}, {"models": ("other",)}):
        with pytest.raises(ValueError, match="supported distinct"):
            StudioProvider(transport=lambda *args: None, api_key="fixture-provider-credential", **changes)


def test_production_provider_uses_lite_for_chat_and_ordered_heavy_route(monkeypatch):
    """Rute produksi bawaan: chat hanya Flash-Lite dan tahap berat berurutan 3.8, 3.6, 3.5 Flash-Lite."""
    monkeypatch.delenv("FORMAT_STUDIO_MODELS", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-provider-credential")
    provider = production_provider()
    assert provider.chat_models == ("gemini-3.5-flash-lite",)
    assert provider.models == ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")


def test_studio_stage_timeouts_give_chat_and_batch_write_distinct_budgets():
    """Chat memakai batas singkat sedangkan penulisan batch diberi ruang untuk keluaran panjang."""
    from compute_worker.service.gemini_stage_fallback import timeout_for_stage
    assert timeout_for_stage("studio_chat") == 45.0
    assert timeout_for_stage("studio_write") == 120.0


def test_dialogue_response_schema_makes_notes_optional_and_word_range_required():
    """Skema respons chat menampilkan user_notes opsional, instructions dan batas kata wajib."""
    from compute_worker.integration.gemini_stage_transport import response_schema_for_v2
    section = response_schema_for_v2("format-studio-dialogue@1.0")["properties"]["specification"]["properties"]["sections"]["items"]
    assert {"instructions", "user_notes", "min_words", "max_words"} <= set(section["properties"])
    assert "description" not in section["properties"]
    assert {"instructions", "min_words", "max_words"} <= set(section["required"])
    assert not {"user_notes", "figures", "tables", "depends_on"} & set(section["required"])


@pytest.mark.asyncio
async def test_default_transport_reuses_persistent_http_client_within_same_loop():
    """Transport bawaan memakai ulang satu AsyncClient per event loop agar tidak mengulang handshake TLS."""
    from compute_worker.integration.gemini_stage_transport import GeminiStageHttpTransport
    transport = GeminiStageHttpTransport(api_key="fixture-provider-credential")
    first = transport._get_shared_client()
    second = transport._get_shared_client()
    assert first is second
    await first.aclose()


@pytest.mark.asyncio
async def test_warmup_job_and_studio_standby_claim_subsequent_turn_without_restart(monkeypatch):
    """Job warmup langsung selesai dan LeaseManager tetap siaga mengklaim giliran Studio berikutnya."""
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from uuid import uuid4
    from compute_worker.domain.job import JobExecutionResult
    from compute_worker.service.format_studio.handler import FormatStudioJobHandler
    from compute_worker.service.lease_manager import LeaseManager

    monkeypatch.setenv("STUDIO_STANDBY_SECONDS", "1.0")
    handler = FormatStudioJobHandler(pool_provider=lambda: None)
    warmup_job = SimpleNamespace(
        id=uuid4(), type="format_studio", payload_ref="warmup", business_key="studio:warmup",
        correlation_id=uuid4(), attempt_count=1,
        lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    chat_job = SimpleNamespace(
        id=uuid4(), type="format_studio", payload_ref="chat-1", business_key="studio:room",
        correlation_id=uuid4(), attempt_count=1,
        lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    assert (await handler.handle(warmup_job, SimpleNamespace(worker_id="w1"))).outcome.value == "succeeded"

    claims = [warmup_job, None, chat_job, None]

    class StandbyRepo:
        """Simulasi antrean di mana giliran chat masuk 250ms sesudah warmup diklaim."""

        async def reclaim_expired(self, now):
            """Tidak ada job kedaluwarsa yang perlu direklaim."""
            return 0

        async def claim_next(self, worker_id, now):
            """Mengeluarkan warmup, jeda kosong singkat, lalu job chat."""
            return claims.pop(0) if claims else None

        async def complete_atomically(self, job, outcome, error_reason):
            """Mencatat penyelesaian job secara sinkron dalam memori."""
            return True

    class StandbyRouter:
        """Menjalankan handler ringan untuk memverifikasi loop siaga."""

        async def route_and_handle(self, job, context):
            """Menyelesaikan kedua job Studio tanpa error."""
            return JobExecutionResult.success()

    manager = LeaseManager(
        StandbyRepo(), StandbyRouter(), "w1",
        invocation_deadline=datetime.now(timezone.utc) + timedelta(minutes=45),
    )
    processed = await manager.execute_bounded_loop(max_jobs=5)
    assert processed == 2
