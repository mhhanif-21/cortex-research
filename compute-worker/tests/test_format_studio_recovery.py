"""Regresi pemisahan resume Studio dan restart generasi laporan biasa."""

from copy import deepcopy
from uuid import uuid4
import pytest
from compute_worker.service.format_studio.pipeline import StudioPipeline
from compute_worker.service.format_studio.storage import StudioStore
from support_format_studio import SPEC, SOURCE, FixtureSources, FixtureProvider


@pytest.mark.asyncio
async def test_studio_resume_after_process_restart_skips_completed_plan(tmp_path):
    """Continue memakai rencana tersimpan dan hanya mengulang tahap yang belum selesai."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    failed = await StudioPipeline(store, FixtureSources(), FixtureProvider("studio_write")).generate(room, SOURCE["id"])
    assert failed["status"] == "paused_provider" and failed["plan"]
    restored_store = StudioStore(tmp_path)
    restored = restored_store.load(room["owner_id"], room["id"])
    provider = FixtureProvider()
    ready = await StudioPipeline(restored_store, FixtureSources(), provider).generate(restored, SOURCE["id"], resume=True)
    assert ready["status"] == "ready"
    assert provider.calls == ["studio_write", "studio_evaluate"]


@pytest.mark.asyncio
async def test_ordinary_report_failure_cancels_and_next_attempt_restarts_plan(tmp_path):
    """Laporan biasa membuat run baru dan tidak melanjutkan rencana percobaan gagal."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    failed = await StudioPipeline(store, FixtureSources(), FixtureProvider("studio_write")).generate(room, SOURCE["id"], mode="report")
    assert failed["status"] == "cancelled"
    provider = FixtureProvider()
    ready = await StudioPipeline(store, FixtureSources(), provider).generate(room, SOURCE["id"], mode="report")
    assert failed["id"] != ready["id"]
    assert provider.calls[0] == "studio_plan"


@pytest.mark.asyncio
async def test_changed_specification_cannot_resume_old_sections(tmp_path):
    """Perubahan aturan membatalkan kelayakan checkpoint Studio yang lama."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    pipeline = StudioPipeline(store, FixtureSources(), FixtureProvider("studio_write"))
    await pipeline.generate(room, SOURCE["id"])
    room["specification"]["instructions"] = "Use a detailed critique"
    with pytest.raises(ValueError, match="Cannot resume"):
        await pipeline.generate(room, SOURCE["id"], resume=True)


PART_TEXTS = (
    "Metode mengurangi memori pelatihan sambil mempertahankan akurasi prediksi. " * 24,
    "Evaluasi mempertahankan akurasi prediksi melalui pembandingan keluaran model pada kondisi pengujian. " * 18,
    "Analisis biaya menunjukkan kebutuhan komputasi menurun tanpa mengorbankan stabilitas pelatihan model. " * 18,
    "Keterbatasan metode muncul ketika ukuran data kecil sehingga generalisasi perlu diuji ulang. " * 16,
)


@pytest.mark.asyncio
async def test_long_section_resume_preserves_completed_writing_unit(tmp_path):
    """Resume melompati unit bagian panjang yang sudah tersimpan sebelum provider gagal.
    Target 800 kata melewati ambang 750 sehingga bagian ditulis dalam empat unit terpisah."""
    from compute_worker.service.gemini_stage_fallback import GeminiProviderExhaustedError

    class PartProvider(FixtureProvider):
        """Mengganti batas provider untuk menguji kegagalan pada unit kedua."""

        def __init__(self, fail_second=False):
            """Mengikat counter unit tanpa mengganti pemrosesan checkpoint."""
            super().__init__()
            self.writes = 0
            self.fail_second = fail_second

        async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
            """Menghasilkan ukuran fixture yang sah atau kegagalan pada unit terpilih."""
            output = await super().invoke(stage, instruction, data, output_model, schema_id, check=check)
            if stage == "studio_write":
                self.writes += 1
                if self.fail_second and self.writes == 2:
                    raise GeminiProviderExhaustedError(())
                # Setiap unit memakai paragraf berbeda karena writer membuang paragraf identik dengan unit sebelumnya.
                output.points[0].text = PART_TEXTS[data["part_index"] - 1]
            return output

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    specification = deepcopy(SPEC)
    specification["sections"][0].update(min_words=700, max_words=900)
    room.update(specification=specification, spec_version=1)
    stopped = await StudioPipeline(store, FixtureSources(), PartProvider(True)).generate(room, SOURCE["id"])
    assert stopped["status"] == "paused_provider"
    assert len(next(iter(stopped["section_parts"].values()))) == 1
    restarted = store.load(room["owner_id"], room["id"])
    provider = PartProvider()
    ready = await StudioPipeline(store, FixtureSources(), provider).generate(restarted, SOURCE["id"], resume=True)
    assert ready["status"] == "ready"
    assert provider.writes == 3


@pytest.mark.asyncio
async def test_ordinary_mode_cannot_resume_a_studio_checkpoint(tmp_path):
    """Mode laporan biasa tidak dapat memakai checkpoint Studio lewat parameter internal."""
    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    pipeline = StudioPipeline(store, FixtureSources(), FixtureProvider("studio_write"))
    await pipeline.generate(room, SOURCE["id"])
    with pytest.raises(ValueError, match="Only Studio"):
        await pipeline.generate(room, SOURCE["id"], mode="report", resume=True)


@pytest.mark.asyncio
async def test_request_budget_pause_is_distinguished_from_external_provider_failure(tmp_path):
    """Batas pemrosesan lokal tidak dilaporkan seolah layanan AI sedang rusak."""
    from compute_worker.service.gemini_stage_fallback import GeminiProviderBudgetExceededError
    from compute_worker.service.format_studio.conversation import StudioConversation

    class BudgetProvider(FixtureProvider):
        """Menghentikan panggilan sebelum jaringan sesuai kontrak anggaran produksi."""

        async def invoke(self, *args, **kwargs):
            """Menghasilkan exception budget yang sama dengan transport existing."""
            raise GeminiProviderBudgetExceededError(())

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    provider = BudgetProvider()
    run = await StudioPipeline(store, FixtureSources(), provider).generate(room, SOURCE["id"])
    assert run["status"] == "paused_provider" and run["failure"] == "request_budget_exhausted"
    StudioConversation(store, FixtureSources(), provider)._run_message(room, run)
    assert "Batas proses sesi" in room["messages"][-1]["text"]
    assert "tidak tersedia" not in room["messages"][-1]["text"]


@pytest.mark.asyncio
async def test_failed_quality_after_resume_continues_independent_example_queue(tmp_path):
    """Contoh berikutnya tetap diproses jika contoh yang dilanjutkan gagal pemeriksaan isi."""
    from compute_worker.service.format_studio.conversation import StudioConversation

    class IndependentSources(FixtureSources):
        """Memisahkan katalog bukti dua contoh sebagaimana acquisition sumber sebenarnya."""

        def load(self, identifier):
            """Menambahkan fakta unik agar checkpoint review tidak berbagi input identik."""
            source = super().load(identifier)
            if identifier != SOURCE["id"]:
                source["sections"][0]["text"] += " This is an independently evaluated second example."
                source["id"] = identifier
            return source

    class RejectFirstReport(FixtureProvider):
        """Menolak review sumber pertama dan menerima contoh independen berikutnya."""

        async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
            """Mengganti verdict jaringan tanpa mengubah mesin repair, cache atau antrean."""
            import json
            output = await super().invoke(stage, instruction, data, output_model, schema_id, check=check)
            if stage == "studio_evaluate" and "second example" not in json.dumps(data):
                output.paragraph_checks[0].supported = False
                output.paragraph_checks[0].issue = "Unsupported statement from external-boundary fixture"
            return output

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1,
                preview_queue=[SOURCE["id"], "2402.00002v1"])
    await StudioPipeline(store, FixtureSources(), FixtureProvider("studio_write")).generate(room, SOURCE["id"])
    service = StudioConversation(store, IndependentSources(), RejectFirstReport())
    restored = await service.continue_room(room["owner_id"], room["id"])
    runs = [restored["runs"][identifier] for identifier in restored["preview_run_ids"]]
    assert [run["status"] for run in runs] == ["failed_quality", "ready"]
    assert runs[1]["paper_id"] == "2402.00002v1" and restored["preview_queue"] == []
    assert restored["state"] == "drafting"
