"""Regresi evaluator semantik lengkap dan penolakan klaim yang tidak didukung."""

from copy import deepcopy
import json
from uuid import uuid4

import pytest

from contracts.format_studio import FormatSpecification, SectionSemanticReview, StudioPlan
from compute_worker.service.format_studio.pipeline import StudioPipeline
from compute_worker.service.format_studio.semantic_review import validate_review
from compute_worker.service.format_studio.storage import StudioStore
from compute_worker.service.gemini_stage_fallback import GeminiProviderExhaustedError
from tests.support_format_studio_review import semantic_review_response
from support_format_studio import FixtureSources, FixtureProvider, SOURCE, SPEC


def review_case():
    """Menyediakan konteks positif minimal yang dapat dimutasi menjadi keluaran evaluator tidak sah."""
    paragraphs = [{"point_id": "response_point", "text": "Metode menjawab kendala memori dengan komponen adaptasi kecil yang tetap menjaga akurasi."}]
    rule = FormatSpecification.model_validate(SPEC).sections[0]
    dependencies = [{"point_id": "problem_point", "text": "Kebutuhan memori terlalu besar."}]
    data = {"section_rule": rule.model_dump(), "paragraphs": paragraphs, "required_problems": dependencies,
            "source": {"evidence_catalog": [{"evidence_id": "s1:e0"}]}}
    result = SectionSemanticReview.model_validate(semantic_review_response({"prompt_text": json.dumps(data)}))
    return result, rule, paragraphs, dependencies, {"s1:e0": {}}


def test_review_cannot_omit_paragraphs_or_fabricate_response_points():
    """Evaluator wajib memeriksa semua paragraf dan menunjuk ID jawaban yang benar-benar ada."""
    result, rule, paragraphs, dependencies, catalog = review_case()
    validate_review(result, rule, paragraphs, dependencies, catalog)
    result.coverage_checks[0].response_point_ids = ["invented_response"]
    with pytest.raises(ValueError, match="actual report"):
        validate_review(result, rule, paragraphs, dependencies, catalog)
    result.paragraph_checks = []
    with pytest.raises(ValueError, match="every report paragraph"):
        validate_review(result, rule, paragraphs, dependencies, catalog)


@pytest.mark.asyncio
async def test_unsupported_claims_never_publish_despite_valid_length_and_evidence_ids(tmp_path):
    """Verdict klaim tak didukung menutup publikasi meskipun seluruh pemeriksaan struktur lulus."""
    class RejectingProvider(FixtureProvider):
        """Mengganti penilaian eksternal dengan temuan substantif yang tidak terselesaikan."""

        async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
            """Mempertahankan protokol valid sambil menandai klaim sebagai tidak didukung."""
            result = await super().invoke(stage, instruction, data, output_model, schema_id, check=check)
            if schema_id == "format-studio-section-review@3.0":
                result.paragraph_checks[0].supported = False
                result.paragraph_checks[0].issue = "The causal explanation is unsupported by the cited source."
            return result

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    run = await StudioPipeline(store, FixtureSources(), RejectingProvider()).generate(room, SOURCE["id"])
    assert run["status"] == "failed_quality" and run["repair_cycle"] == 2
    assert not run.get("document") and not list((tmp_path / "reports").glob("*.html"))
    assert any("unsupported" in finding["issue"] for finding in run["quality_findings"])


@pytest.mark.asyncio
@pytest.mark.parametrize("policy_changed", [False, True])
async def test_resume_preserves_completed_section_reviews(tmp_path, monkeypatch, policy_changed):
    """Resume memakai review selesai kecuali kebijakan evaluator benar-benar berubah."""
    class TwoSectionProvider(FixtureProvider):
        """Mengganti batas provider untuk rencana dua bagian dan interupsi evaluator terakhir."""

        def __init__(self, fail_second=False):
            """Mengikat penghitung evaluator yang diulang proses baru."""
            super().__init__()
            self.reviews = 0
            self.fail_second = fail_second

        async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
            """Menghasilkan bentuk bagian dinamis tanpa mengganti algoritma checkpoint produksi."""
            if schema_id == "format-studio-plan@1.0":
                return StudioPlan(sections=[{"section_id": rule["id"], "key_points": ["Memory and accuracy"],
                    "evidence": [{"evidence_id": "s1:e0"}], "visual_ids": [], "visual_reason": ""}
                    for rule in data["specification"]["sections"]])
            if schema_id == "format-studio-section-review@3.0":
                self.reviews += 1
                if self.fail_second and self.reviews == 2:
                    raise GeminiProviderExhaustedError(())
            result = await super().invoke(stage, instruction, data, output_model, schema_id, check=check)
            if stage == "studio_write":
                if hasattr(result, "section_id") and "section_rule" in data:
                    result.section_id = data["section_rule"]["id"]
            return result

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    spec = deepcopy(SPEC)
    spec["sections"].append(dict(spec["sections"][0], id="benefit", title="Benefit"))
    room.update(specification=spec, spec_version=1)
    paused = await StudioPipeline(store, FixtureSources(), TwoSectionProvider(True)).generate(room, SOURCE["id"])
    assert paused["status"] == "paused_provider" and len(paused["section_reviews"]) == 1
    restored = store.load(room["owner_id"], room["id"])
    if policy_changed:
        from compute_worker.service.format_studio import semantic_review
        monkeypatch.setattr(semantic_review, "INSTRUCTION", semantic_review.INSTRUCTION + "\nVerify experimental scope.")
    provider = TwoSectionProvider()
    ready = await StudioPipeline(store, FixtureSources(), provider).generate(restored, SOURCE["id"], resume=True)
    assert ready["status"] == "ready" and provider.reviews == (2 if policy_changed else 1)


@pytest.mark.asyncio
async def test_review_receives_original_evidence_outside_the_writers_selected_sections(tmp_path):
    """Evaluator dapat memeriksa fakta atau batasan sumber yang tidak dipilih planner dan writer."""
    class CompleteSources(FixtureSources):
        """Menyediakan bagian sumber tambahan yang sengaja tidak dipilih rencana fixture."""

        def load(self, identifier):
            """Mempertahankan sumber lengkap, termasuk bagian yang bukan kutipan writer."""
            source = super().load(identifier)
            source["sections"].append({"id": "s2", "heading": "Additional source context",
                                       "text": "The result only applies to the tested hardware and task."})
            return source

    class InspectingProvider(FixtureProvider):
        """Memeriksa payload yang benar-benar dikirim kepada batas evaluator."""

        async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
            """Menolak test jika konteks reviewer dibatasi oleh kutipan yang dipilih writer."""
            if stage == "studio_evaluate":
                catalog = json.loads(data["prompt_text"])["source"]["evidence_catalog"]
                assert {item["evidence_id"] for item in catalog} == {"s1:e0", "s2:e0"}
            return await super().invoke(stage, instruction, data, output_model, schema_id, check=check)

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    run = await StudioPipeline(store, CompleteSources(), InspectingProvider()).generate(room, SOURCE["id"])
    assert run["status"] == "ready"


@pytest.mark.asyncio
@pytest.mark.parametrize("supported", [True, False])
async def test_redundancy_repair_preserves_content_without_hiding_unsupported_claims(tmp_path, supported):
    """Duplikat terverifikasi dibuang tanpa rewrite; klaim tak didukung tetap menggagalkan publikasi."""
    class RedundantProvider(FixtureProvider):
        """Mengganti batas writer/evaluator untuk menguji gate pengulangan semantik."""

        async def invoke(self, stage, instruction, data, output_model, schema_id, *, check=None):
            """Mengembalikan dua parafrasa dan verdict ulang yang sah untuk paragraf kedua."""
            result = await super().invoke(stage, instruction, data, output_model, schema_id, check=check)
            if stage == "studio_write":
                sec = result.sections[0] if hasattr(result, "sections") else result
                sec.points.append(sec.points[0].model_copy(update={
                    "id": "paraphrase", "text": "Penggunaan memori pelatihan menjadi lebih sedikit melalui metode ini."}))
            elif stage == "studio_evaluate":
                result.paragraph_checks[0].supported = supported
                if len(result.paragraph_checks) > 1:
                    result.paragraph_checks[1].distinct = False
                    result.paragraph_checks[1].repeats_point_ids = [result.paragraph_checks[0].point_id]
            return result

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    provider = RedundantProvider()
    run = await StudioPipeline(store, FixtureSources(), provider).generate(room, SOURCE["id"])
    if supported:
        assert run["status"] == "ready" and run["repair_cycle"] == 1
        assert provider.calls.count("studio_write") == 1
        assert len(run["outputs"][0]["points"]) == 1
        assert run["outputs"][0]["points"][0]["text"] == "Metode mengurangi memori pelatihan."
    else:
        assert run["status"] == "failed_quality" and run.get("document") is None
        assert any("unsupported" in finding["issue"] for finding in run["quality_findings"])
