"""Verifikasi percakapan, persetujuan dua tahap dan idempotency room Studio."""

from copy import deepcopy
from uuid import uuid4
import pytest
from compute_worker.service.format_studio.conversation import StudioConversation
from compute_worker.service.format_studio.storage import StudioStore
from support_format_studio import SPEC, SOURCE, FixtureSources, FixtureProvider


@pytest.mark.asyncio
async def test_preview_summary_and_publish_are_separate_and_duplicate_chat_is_idempotent(tmp_path):
    """Coba tidak menerbitkan format; simpan memerlukan persetujuan ringkasan mutakhir."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room["examples"] = [SOURCE["id"]]
    store.save(room)
    provider = FixtureProvider(decisions=[
        {"intent": "preview", "reply": "Saya coba", "specification": deepcopy(SPEC)},
        {"intent": "summarize", "reply": "Berikut aturan final"},
        {"intent": "publish", "reply": "Saya simpan"},
    ])
    service = StudioConversation(store, FixtureSources(), provider)
    request_id = str(uuid4())
    preview = await service.chat(room["owner_id"], room["id"], "Oke coba buat", request_id)
    assert preview["state"] == "preview_ready" and preview["published"] is None
    calls = len(provider.calls)
    await service.chat(room["owner_id"], room["id"], "Oke coba buat", request_id)
    assert len(provider.calls) == calls
    summarized = await service.chat(room["owner_id"], room["id"], "Jelaskan final, jangan simpan dulu", str(uuid4()))
    assert summarized["state"] == "awaiting_confirmation" and summarized["published"] is None
    assert "depends_on=" not in summarized["summary"]["text"]
    assert summarized["messages"][-1]["artifact_type"] == "format_draft"
    assert summarized["messages"][-1]["specification_snapshot"] == SPEC
    saved = await service.chat(room["owner_id"], room["id"], "Setuju simpan", str(uuid4()))
    assert saved["state"] == "published"


@pytest.mark.asyncio
async def test_clarification_does_not_generate_and_revision_invalidates_approval(tmp_path):
    """Pertanyaan visual menunggu jawaban dan revisi membatalkan ringkasan lama."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room["summary"] = {"spec_hash": "old"}
    store.save(room)
    provider = FixtureProvider(decisions=[{"intent": "revise", "reply": "Gambar perlu atau tidak?",
        "specification": deepcopy(SPEC), "clarification_required": True}])
    updated = await StudioConversation(store, FixtureSources(), provider).chat(
        room["owner_id"], room["id"], "Saya belum yakin gambar", str(uuid4()))
    assert provider.calls == ["studio_chat"]
    assert updated["summary"] is None and updated["runs"] == {}


@pytest.mark.asyncio
async def test_example_feedback_reaches_planning_writing_and_review_without_changing_format(tmp_path):
    """Koreksi contoh diteruskan ke generator dan membatalkan persetujuan lama meski format tetap."""
    class CapturingProvider(FixtureProvider):
        """Mencatat input batas model untuk memeriksa propagasi feedback pengguna."""

        async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
            """Mempertahankan respons fixture sambil menyimpan snapshot input setiap tahap."""
            self.inputs.append((stage, deepcopy(data)))
            return await super().invoke(stage, instruction, data, output_model, schema_id, check=check)

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room["examples"] = [SOURCE["id"]]
    store.save(room)
    provider = CapturingProvider(decisions=[
        {"intent": "preview", "reply": "Saya coba", "specification": deepcopy(SPEC)},
        {"intent": "preview", "reply": "Saya koreksi contoh", "example_feedback": [
            {"paper_id": SOURCE["id"], "instructions": "Explain a distinct causal detail; do not repeat."}]},
    ])
    provider.inputs = []
    service = StudioConversation(store, FixtureSources(), provider)
    first = await service.chat(room["owner_id"], room["id"], "Oke coba", str(uuid4()))
    service._summarize(first)
    store.save(first)
    provider.inputs.clear()
    updated = await service.chat(room["owner_id"], room["id"], "Masih mengulang; tolong perbaiki contohnya", str(uuid4()))
    assert updated["spec_version"] == 1 and updated["summary"] is None
    run = updated["runs"][updated["active_run"]]
    assert run["previous_run_id"] and "distinct causal" in run["user_feedback"]
    assert all("previous_example_draft" not in data for _, data in provider.inputs)
    assert any("distinct causal" in str(data) for stage, data in provider.inputs if stage == "studio_plan")
    assert any("distinct causal" in str(data) for stage, data in provider.inputs if stage == "studio_write")
    assert any("distinct causal" in data["prompt_text"] for stage, data in provider.inputs if stage == "studio_evaluate")


@pytest.mark.asyncio
async def test_discuss_intent_leaves_spec_unmodified_without_artifacts(tmp_path):
    """Sapaan santai atau diskusi umum tidak mengubah aturan dan tidak memicu pembuatan artefak."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    provider = FixtureProvider(decisions=[
        {"intent": "discuss", "reply": "Halo! Format laporan seperti apa yang ingin Anda rancang hari ini?"}
    ])
    service = StudioConversation(store, FixtureSources(), provider)
    updated = await service.chat(room["owner_id"], room["id"], "Halo apa kabar", str(uuid4()))
    assert updated["specification"] is None
    assert updated["state"] == "drafting"
    last_msg = updated["messages"][-1]
    assert last_msg["role"] == "assistant"
    assert last_msg["intent"] == "discuss"
    assert last_msg.get("artifact_type") is None
    assert last_msg.get("specification_snapshot") is None


@pytest.mark.asyncio
async def test_first_revision_produces_format_draft_artifact_and_target_sections(tmp_path):
    """Revisi format pertama menghasilkan artefak format_draft dan metadata bagian terarah."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    provider = FixtureProvider(decisions=[{
        "intent": "revise",
        "reply": "Format awal telah saya rancang dengan bagian Ringkasan dan Metode.",
        "specification": deepcopy(SPEC),
        "target_section_ids": ["idea"],
    }])
    service = StudioConversation(store, FixtureSources(), provider)
    updated = await service.chat(room["owner_id"], room["id"], "Tolong buatkan format laporan ringkas", str(uuid4()))
    assert updated["spec_version"] == 1
    assert updated["specification"] == SPEC
    last_msg = updated["messages"][-1]
    assert last_msg["artifact_type"] == "format_draft"
    assert last_msg["specification_snapshot"] == SPEC
    assert last_msg["updated_sections"] == ["idea"]


@pytest.mark.asyncio
async def test_revise_and_preview_combined_produces_both_format_draft_and_example_report(tmp_path):
    """Revisi disertai permintaan pratinjau menghasilkan format draft dan artefak contoh laporan."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room["examples"] = [SOURCE["id"]]
    store.save(room)
    provider = FixtureProvider(decisions=[{
        "intent": "revise",
        "reply": "Aturan format diperbarui dan saya buatkan langsung contoh laporannya.",
        "specification": deepcopy(SPEC),
        "target_section_ids": ["idea"],
        "preview_requested": True,
    }])
    service = StudioConversation(store, FixtureSources(), provider)
    updated = await service.chat(room["owner_id"], room["id"], "Perbarui dan langsung buat contoh ya", str(uuid4()))
    messages = [m for m in updated["messages"] if m["role"] == "assistant"]
    draft_msg = next((m for m in messages if m.get("artifact_type") == "format_draft"), None)
    example_msg = next((m for m in messages if m.get("artifact_type") == "example_report"), None)
    assert draft_msg is not None
    assert draft_msg["specification_snapshot"] == SPEC
    assert example_msg is not None
    assert example_msg["status"] == "ready"


@pytest.mark.asyncio
async def test_preview_without_attached_examples_responds_politely_without_crashing(tmp_path):
    """Permintaan preview saat belum ada paper contoh tidak melemparkan exception melainkan panduan ramah."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    store.save(room)
    provider = FixtureProvider(decisions=[{
        "intent": "preview",
        "reply": "Saya akan buatkan contoh laporan sekarang.",
    }])
    service = StudioConversation(store, FixtureSources(), provider)
    updated = await service.chat(room["owner_id"], room["id"], "Coba buat contoh dong", str(uuid4()))
    assert updated["state"] == "drafting"
    last_msg = updated["messages"][-1]
    assert "Belum ada paper contoh" in last_msg["text"]


@pytest.mark.asyncio
async def test_long_conversation_preserves_semantic_summary_in_tier2_memory(tmp_path):
    """Percakapan panjang mempertahankan memori semantik Tier-2 melalui conversation_summary."""
    class MemoryCapturingProvider(FixtureProvider):
        """Mencatat input invocation untuk memverifikasi propagasi conversation_summary."""

        def __init__(self, decisions):
            super().__init__(decisions=decisions)
            self.captured_inputs = []

        async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
            self.captured_inputs.append((stage, deepcopy(data)))
            return await super().invoke(stage, instruction, data, output_model, schema_id, check=check)

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    provider = MemoryCapturingProvider(decisions=[
        {
            "intent": "discuss",
            "reply": "Dipahami, Anda menyukai format bernada analitis.",
            "updated_conversation_summary": "User prefers analytical tone and at most 3 sections.",
        },
        {
            "intent": "discuss",
            "reply": "Siap, saya catat preferensi tambahan tersebut.",
        },
    ])
    service = StudioConversation(store, FixtureSources(), provider)
    first = await service.chat(room["owner_id"], room["id"], "Saya mau analisis mendalam", str(uuid4()))
    assert first["conversation_summary"] == "User prefers analytical tone and at most 3 sections."
    await service.chat(room["owner_id"], room["id"], "Dan jangan terlalu panjang ya", str(uuid4()))
    second_chat_input = [data for stage, data in provider.captured_inputs if stage == "studio_chat"][1]
    assert second_chat_input["conversation_summary"] == "User prefers analytical tone and at most 3 sections."


@pytest.mark.asyncio
async def test_quota_429_sets_paused_quota_and_system_notice(tmp_path):
    """Kegagalan kuota 429 dari provider mencatat status paused_quota dan pemberitahuan sistem."""
    from types import SimpleNamespace
    from compute_worker.service.gemini_stage_fallback import GeminiProviderExhaustedError
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))

    class QuotaFailingProvider(FixtureProvider):
        async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
            attempt = SimpleNamespace(
                model="gemini-3.5-flash-lite",
                stage=stage,
                failure_kind="http_429",
            )
            raise GeminiProviderExhaustedError((attempt,))

    service = StudioConversation(store, FixtureSources(), QuotaFailingProvider())
    updated = await service.chat(room["owner_id"], room["id"], "Halo", str(uuid4()))
    assert updated["state"] == "paused_quota"
    last_msg = updated["messages"][-1]
    assert last_msg.get("system_notice") is True
    assert last_msg["status"] == "paused_quota"
