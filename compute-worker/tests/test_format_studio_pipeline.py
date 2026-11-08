"""Regresi bukti ber-ID, keterkaitan poin, angka dan visual pada format custom."""

from copy import deepcopy
import pytest
from contracts.format_studio import FormatSpecification, SectionOutput, SourceEvidence
from contracts.format_studio import StudioPlan
from compute_worker.service.format_studio.quality import (
    bind_evidence, evidence_findings, section_findings, report_findings,
    validate_plan,
)
from compute_worker.service.format_studio.rendering import render_report
from support_format_studio import SOURCE, SPEC, OUTPUT, PLAN


def test_numeric_value_must_match_complete_source_token():
    """Angka 25 tidak dianggap didukung hanya karena sumber mengandung 1.25."""
    source = deepcopy(SOURCE)
    source["sections"][0]["text"] += " The measured value is 1.25."
    output = SectionOutput.model_validate(OUTPUT)
    bind_evidence(output.points[0].evidence, source)
    output.points[0].text = "Pengukuran mencatat nilai 25 pada eksperimen."
    issues = section_findings(FormatSpecification.model_validate(SPEC).sections[0], output, source, [])
    assert any("unsupported tokens: 25" in issue for issue in issues)


def test_required_original_visual_unavailable_asks_before_substitution():
    """Aset asli yang gagal diambil menghasilkan klarifikasi, bukan gambar buatan atau pengganti diam-diam."""
    source = deepcopy(SOURCE)
    source["visuals"] = [{"id": "figure1", "kind": "figure", "caption": "Original mechanism", "available": False,
                          "asset_path": None, "table_rows": []}]
    specification = FormatSpecification.model_validate(SPEC)
    specification.sections[0].figures = "required"
    plan = StudioPlan.model_validate(deepcopy(PLAN))
    plan.sections[0].visual_ids = ["figure1"]
    result = validate_plan(plan, specification, source)
    assert "tidak dapat diambil" in result.clarification_question
    assert result.sections[0].visual_ids == []


def test_unknown_visual_and_forbidden_available_image_are_rejected():
    """Klarifikasi tidak mengizinkan ID visual rekaan atau gambar yang dilarang pengguna."""
    plan = StudioPlan.model_validate(deepcopy(PLAN))
    plan.sections[0].visual_ids = ["invented"]
    with pytest.raises(ValueError, match="invents"):
        validate_plan(plan, FormatSpecification.model_validate(SPEC), SOURCE)
    source = deepcopy(SOURCE)
    source["visuals"] = [{"id": "figure1", "kind": "figure", "caption": "Original", "available": True,
                          "asset_path": None, "table_rows": []}]
    plan.sections[0].visual_ids = ["figure1"]
    with pytest.raises(ValueError, match="prohibited"):
        validate_plan(plan, FormatSpecification.model_validate(SPEC), source)


def test_reference_labels_preserve_metadata_and_do_not_replace_substrings():
    """Menyebut hubungan antarpoin dengan label pembaca serta batas token yang tepat."""
    from compute_worker.service.format_studio.references import readable_references
    specification = FormatSpecification.model_validate(SPEC)
    text = "Menjawab idea_memory; bukan idea_memory_extra."
    result = readable_references(text, [OUTPUT], specification)
    assert result == "Menjawab poin pertama pada bagian Idea; bukan idea_memory_extra."
    assert OUTPUT["points"][0]["id"] == "idea_memory"


def test_indonesian_format_rejects_english_paragraphs():
    """Kutipan istilah teknis tidak menjadi izin untuk paragraf berbahasa Inggris."""
    output = SectionOutput.model_validate(OUTPUT)
    bind_evidence(output.points[0].evidence, SOURCE)
    output.points[0].text = "The method is based on the approach which was used for the prediction of the result."
    findings = report_findings(FormatSpecification.model_validate(SPEC), [output.model_dump()], SOURCE)
    assert any("Indonesian" in item["issue"] for item in findings)


def test_evidence_is_bound_to_source_and_unknown_ids_are_rejected():
    """Mengisi kutipan dari sumber dan tidak memercayai kutipan rekaan provider."""
    evidence = SourceEvidence(evidence_id="s1:e0", quote="fabricated", source_section_id="foreign")
    bind_evidence([evidence], SOURCE)
    assert evidence.quote == SOURCE["sections"][0]["text"]
    assert evidence.source_section_id == "s1"
    assert evidence_findings([evidence], SOURCE) == []
    invalid = SourceEvidence(evidence_id="s1:invented")
    bind_evidence([invalid], SOURCE)
    assert evidence_findings([invalid], SOURCE)


def test_coverage_is_distinct_from_context_dependency():
    """Dependensi konteks tidak dipaksakan menjadi kewajiban menjawab semua poin."""
    first = SectionOutput.model_validate(OUTPUT)
    second = deepcopy(SPEC["sections"][0]) | {"id": "limitations", "depends_on": ["idea"]}
    spec = FormatSpecification.model_validate(SPEC | {"sections": [SPEC["sections"][0], second]})
    output = SectionOutput.model_validate(dict(OUTPUT, section_id="limitations",
        points=[dict(OUTPUT["points"][0], id="limitations_memory")]))
    bind_evidence(output.points[0].evidence, SOURCE)
    assert section_findings(spec.sections[1], output, SOURCE, [first.model_dump()]) == []
    spec.sections[1].coverage_from = ["idea"]
    assert any("missing dependency" in issue for issue in section_findings(spec.sections[1], output, SOURCE, [first.model_dump()]))


def test_numbers_and_internal_ids_cannot_silently_enter_prose():
    """Menolak angka tak didukung serta label internal yang tercetak pada narasi."""
    output = SectionOutput.model_validate(OUTPUT)
    bind_evidence(output.points[0].evidence, SOURCE)
    output.points[0].text = "Hasil meningkat 987654321 persen menurut idea_memory."
    rule = FormatSpecification.model_validate(SPEC).sections[0]
    issues = section_findings(rule, output, SOURCE, [])
    assert any("unsupported tokens" in issue for issue in issues)
    assert any("internal point IDs" in issue for issue in issues)


def test_renderer_escapes_prose_and_preserves_original_table_cells():
    """Merender tabel asli tanpa menjalankan markup yang dimasukkan provider."""
    source = deepcopy(SOURCE)
    source["visuals"] = [{"id": "t1", "kind": "table", "caption": "Original results", "available": True,
                          "asset_path": None, "table_rows": [["Metric", "1.25"]]}]
    output = deepcopy(OUTPUT) | {"visual_ids": ["t1"]}
    output["points"][0]["text"] = "<script>alert(1)</script>"
    html = render_report(FormatSpecification.model_validate(SPEC), source, [output], {})
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "<td>1.25</td>" in html


def test_renderer_rejects_uncontrolled_image_urls():
    """Gambar hasil hanya dapat menunjuk aset sumber yang dimaterialisasi backend."""
    source = deepcopy(SOURCE)
    source["visuals"] = [{"id": "f1", "kind": "figure", "caption": "Figure", "available": True,
                          "asset_path": "https://foreign.example/image", "table_rows": []}]
    with pytest.raises(ValueError, match="materialized"):
        render_report(FormatSpecification.model_validate(SPEC), source, [dict(OUTPUT, visual_ids=["f1"])], {})


def test_visual_references_use_original_caption_labels_without_changing_metadata():
    """ID visual hanya menjadi metadata dan narasi memakai nomor asli caption sumber."""
    from contracts.format_studio import FormatSpecification
    from compute_worker.service.format_studio.references import readable_references
    from support_format_studio import SPEC

    spec = FormatSpecification.model_validate(SPEC)
    visuals = [{"id": "S7.F3", "kind": "figure", "caption": "Figure 3: Original subspace analysis"},
               {"id": "S5.T2", "kind": "table", "caption": "Table 2: Original experiment"}]
    text = readable_references("Lihat S7.F3 dan S5.T2.", [], spec, visuals)
    assert text == "Lihat Gambar 3 dan Tabel 2."
    assert readable_references("Gambar S7.F3 dan Tabel S5.T2.", [], spec, visuals) == "Gambar 3 dan Tabel 2."
    assert visuals[0]["id"] == "S7.F3"



def test_source_section_numbers_are_allowed_numeric_references():
    """Rujukan nomor bagian yang ada di sumber tidak dianggap angka eksperimen rekaan."""
    from compute_worker.service.format_studio.quality import source_number_tokens

    source = deepcopy(SOURCE)
    source["sections"][0]["heading"] = "6.1 Machine Translation"
    assert "6.1" in source_number_tokens(source)


def test_caption_evidence_alias_maps_only_to_an_existing_source_visual():
    """Alias caption dapat dipakai jika asetnya ada, sementara identitas rekaan tetap ditolak."""
    source = deepcopy(SOURCE)
    source["visuals"] = [{"id": "S6.T2", "kind": "table", "caption": "Table 2: Measurements",
                          "source_section_id": "s1", "table_rows": [["Metric", "Value"]], "available": True}]
    spec = deepcopy(SPEC)
    spec["sections"][0]["tables"] = "required"
    plan = deepcopy(PLAN)
    plan["sections"][0]["visual_ids"] = ["visual:S6.T2"]
    validated = validate_plan(StudioPlan.model_validate(plan), FormatSpecification.model_validate(spec), source)
    assert validated.sections[0].visual_ids == ["S6.T2"]
    plan["sections"][0]["visual_ids"] = ["visual:invented"]
    with pytest.raises(ValueError, match="invents"):
        validate_plan(StudioPlan.model_validate(plan), FormatSpecification.model_validate(spec), source)


def test_numeric_tokens_preserve_full_values_with_units_and_normalize_safe_decimal_aliases():
    """Desimal lokal bernilai sama diperbaiki tanpa menerima substring angka atau pemisah ambigu."""
    from compute_worker.service.format_studio.quality import numeric_tokens, canonicalize_numeric_prose

    assert numeric_tokens("1.25TB, 175B, skor 28.4. dan 1,000 unit") == {"1.25", "175", "28.4", "1,000"}
    assert "25" not in numeric_tokens("1.25TB")
    assert canonicalize_numeric_prose("Data 4,5 juta; skor 1,25. Bukan 25.", {"4.5", "1.25"}) == "Data 4.5 juta; skor 1.25. Bukan 25."
    assert canonicalize_numeric_prose("Nilai 1,234", {"1.234"}) == "Nilai 1,234"


def test_build_section_batches_partitions_adaptively():
    """Pembagian batch adaptif mengelompokkan sampai 3 bagian dan memisahkan bagian besar."""
    from compute_worker.service.format_studio.writing import build_section_batches

    two_sec_spec = FormatSpecification.model_validate({
        "name": "Two Sections", "language": "Indonesian", "instructions": "Explain",
        "sections": [
            {"id": "s1", "title": "S1", "instructions": "Intro", "min_words": 100, "max_words": 200,
             "required_topics": [], "depends_on": [], "coverage_from": [], "figures": "never", "tables": "never"},
            {"id": "s2", "title": "S2", "instructions": "Body", "min_words": 150, "max_words": 250,
             "required_topics": [], "depends_on": [], "coverage_from": [], "figures": "never", "tables": "never"},
        ],
        "length_rules": [],
    })
    batches = build_section_batches(["s1", "s2"], two_sec_spec)
    assert batches == [["s1", "s2"]]

    four_sec_spec = FormatSpecification.model_validate({
        "name": "Four Sections", "language": "Indonesian", "instructions": "Explain",
        "sections": [
            {"id": f"s{i}", "title": f"S{i}", "instructions": "Text", "min_words": 50, "max_words": 150,
             "required_topics": [], "depends_on": [], "coverage_from": [], "figures": "never", "tables": "never"}
            for i in range(1, 5)
        ],
        "length_rules": [],
    })
    batches_4 = build_section_batches([f"s{i}" for i in range(1, 5)], four_sec_spec)
    assert batches_4 == [["s1", "s2", "s3"], ["s4"]]

    large_sec_spec = FormatSpecification.model_validate({
        "name": "Large Section", "language": "Indonesian", "instructions": "Explain",
        "sections": [
            {"id": "small", "title": "Small", "instructions": "Short", "min_words": 50, "max_words": 150,
             "required_topics": [], "depends_on": [], "coverage_from": [], "figures": "never", "tables": "never"},
            {"id": "large", "title": "Large", "instructions": "Long", "min_words": 300, "max_words": 550,
             "required_topics": [], "depends_on": [], "coverage_from": [], "figures": "never", "tables": "never"},
        ],
        "length_rules": [],
    })
    batches_large = build_section_batches(["small", "large"], large_sec_spec)
    assert batches_large == [["small"], ["large"]]


@pytest.mark.asyncio
async def test_adaptive_batch_write_pipeline_execution(tmp_path):
    """Pipeline penulisan batch menghasilkan ReportDocument lengkap dan validasi deterministik."""
    from uuid import uuid4
    from compute_worker.service.format_studio.pipeline import StudioPipeline
    from compute_worker.service.format_studio.storage import StudioStore
    from support_format_studio import FixtureSources, FixtureProvider

    store = StudioStore(tmp_path)
    room = store.create(str(uuid4()))
    room.update(specification=deepcopy(SPEC), spec_version=1)
    provider = FixtureProvider()
    pipeline = StudioPipeline(store, FixtureSources(), provider)
    run = await pipeline.generate(room, SOURCE["id"])
    assert run["status"] == "ready"
    assert "document" in run
    assert run["document"]["format_key"] == room["id"]
    assert len(run["outputs"]) == 1
    assert run["outputs"][0]["section_id"] == "idea"
