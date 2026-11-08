"""Verifikasi batas attachment arXiv dan cache sumber lokal tanpa provider nyata."""

import json
from uuid import uuid4
import pytest
from compute_worker.service.format_studio.sources import StudioSources
from compute_worker.service.format_studio.storage import StudioStore
from compute_worker.service.format_studio.conversation import StudioConversation
from support_format_studio import SOURCE, FixtureProvider


@pytest.mark.asyncio
async def test_cached_reference_is_reused_and_attachment_is_deduplicated(tmp_path):
    """Menempel ulang ID sama tidak menggandakan contoh atau men-submit paper biasa."""
    store = StudioStore(tmp_path)
    store.artifacts.put_immutable(key=f'sources/{SOURCE["id"]}.json', payload=json.dumps(SOURCE).encode(),
                                 content_type="application/json", metadata={})
    sources = StudioSources(store)
    room = store.create(str(uuid4()))
    service = StudioConversation(store, sources, FixtureProvider())
    await service.attach(room["owner_id"], room["id"], SOURCE["id"])
    restored = await service.attach(room["owner_id"], room["id"], SOURCE["id"])
    assert restored["examples"] == [SOURCE["id"]]
    assert restored["runs"] == {}


@pytest.mark.asyncio
async def test_foreign_url_is_rejected_before_acquisition(tmp_path):
    """Menolak URL umum tanpa melakukan akses jaringan."""
    with pytest.raises(ValueError):
        await StudioSources(StudioStore(tmp_path)).attach("https://example.org/paper")


@pytest.mark.asyncio
async def test_three_examples_allow_duplicate_but_reject_fourth_before_network(tmp_path):
    """Batas contoh tidak menolak duplikat sah dan tidak mengambil sumber keempat."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room["examples"] = ["2401.00001v1", "2402.00002v1", "2403.00003v1"]
    store.save(room)
    service = StudioConversation(store, StudioSources(store), FixtureProvider())
    duplicate = await service.attach(room["owner_id"], room["id"], "2401.00001")
    assert len(duplicate["examples"]) == 3
    with pytest.raises(ValueError, match="at most three"):
        await service.attach(room["owner_id"], room["id"], "2404.00004v1")


def paper(sections, visuals=()):
    """Membentuk sumber minimal dengan bagian dan visual yang ditentukan skenario."""
    return {"id": "2405.00005v1", "title": "Budget paper", "source_hash": "sha256:test", "visuals": list(visuals),
            "sections": [{"id": key, "heading": heading, "text": "word " * (size // 5)} for key, heading, size in sections]}


def visual(identifier, kind, available):
    """Membentuk metadata visual dengan status ketersediaan eksplisit."""
    return {"id": identifier, "kind": kind, "caption": f"Caption {identifier}", "source_section_id": "main",
            "table_rows": [["a"]] if kind == "table" else [], "asset_path": "/assets/x" if kind == "figure" else None,
            "available": available}


def test_chat_summary_reports_metadata_and_available_visual_counts_without_source_text(tmp_path):
    """Ringkasan chat memuat judul, heading dan jumlah visual tersedia, tanpa teks mentah paper."""
    source = paper([("main", "Method", 100), ("results", "Results", 100)], [
        visual("f1", "figure", True), visual("f2", "figure", False), visual("t1", "table", True)])
    summary = StudioSources(StudioStore(tmp_path)).chat_summary(source)
    assert summary == {"id": "2405.00005v1", "title": "Budget paper", "section_headings": ["Method", "Results"],
                       "available_figures": 1, "available_tables": 1}
    assert "word" not in json.dumps(summary)


def test_durable_sources_delegate_chat_summary_to_local_summary(tmp_path):
    """Sumber durable memakai ringkasan metadata yang identik dengan sumber lokal."""
    from compute_worker.service.format_studio.durable_sources import DurableStudioSources
    local = StudioSources(StudioStore(tmp_path))
    durable = DurableStudioSources(local, {"sources": {}}, uuid4(), uuid4(), None, attempt_key="test")
    source = paper([("main", "Method", 100)])
    assert durable.chat_summary(source) == local.chat_summary(source)


def test_context_below_budget_keeps_every_section_and_stays_complete(tmp_path):
    """Sumber yang muat tidak dipangkas dan tetap ditandai lengkap."""
    context = StudioSources(StudioStore(tmp_path)).context(paper([("main", "Method", 100), ("refs", "References", 100)]), budget=500)
    assert context["source_complete"] is True and context["omitted_sections"] == []
    assert [item["id"] for item in context["outline"]] == ["main", "refs"]


def test_context_drops_references_before_appendix_and_keeps_core_evidence_ids(tmp_path):
    """Referensi dibuang lebih dulu, lampiran hanya jika masih melebihi anggaran, ID bukti inti tetap sama."""
    source = paper([("main", "Method", 400), ("refs", "6 References", 200), ("appx", "Appendix A Details", 300)])
    sources = StudioSources(StudioStore(tmp_path))
    first = sources.context(source, budget=750)
    assert [item["id"] for item in first["outline"]] == ["main", "appx"]
    assert first["source_complete"] is False and first["omitted_sections"] == [{"id": "refs", "heading": "6 References"}]
    second = sources.context(source, budget=650)
    assert [item["id"] for item in second["outline"]] == ["main"]
    assert {item["id"] for item in second["omitted_sections"]} == {"refs", "appx"}
    identifiers = {item["evidence_id"] for item in second["evidence_catalog"]}
    assert identifiers and all(identifier.startswith("main:") for identifier in identifiers)


def test_context_rejects_source_whose_core_sections_exceed_budget(tmp_path):
    """Bagian inti yang melebihi anggaran tidak dipotong diam-diam dan ditolak secara eksplisit."""
    from compute_worker.service.format_studio.sources import SourceContextLimitError
    source = paper([("main", "Method", 800), ("refs", "References", 100)])
    with pytest.raises(SourceContextLimitError):
        StudioSources(StudioStore(tmp_path)).context(source, budget=700)
