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
