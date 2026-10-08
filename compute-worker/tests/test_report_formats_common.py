"""Tes deterministik fondasi format laporan produksi (tanpa panggilan LLM)."""

from __future__ import annotations

from compute_worker.service.html_paper_normalizer_models import (
    NormalizedPaper,
    SourcePosition,
    SourceSection,
    VisualRecord,
)
from compute_worker.service.report_formats.language import is_indonesian_text
from compute_worker.service.report_formats.number_check import (
    number_in_text,
    unsupported_numbers,
)
from compute_worker.service.report_formats.paper_text import build_paper_text
from compute_worker.service.report_formats.schema import schema_array, schema_object


def _position() -> SourcePosition:
    return SourcePosition(line=1, column=0)


def _section(section_id: str, heading: str, text: str) -> SourceSection:
    return SourceSection(
        section_id=section_id,
        heading=heading,
        source_heading_level=2,
        heading_level=2,
        parent_section_id=None,
        source_order=1,
        direct_text=text,
        kind="content_section",
        excluded_reason=None,
        source_position=_position(),
    )


def _table() -> VisualRecord:
    return VisualRecord(
        visual_id="table-1",
        kind="table",
        source_section_id="s1",
        source_order=2,
        caption="Hasil utama",
        assets=(),
        table_rows=(("Model", "Accuracy"), ("Baseline", "83.00")),
        has_inline_svg=False,
        source_position=_position(),
    )


def _paper() -> NormalizedPaper:
    section = _section("s1", "Method", "Kami mengusulkan metode baru.")
    return NormalizedPaper(
        schema_id="normalized-paper",
        schema_version="2.0",
        pipeline_version="html_single_paper_v2",
        paper_identifier="arxiv:2608.20627v1",
        title="A Study",
        source_mode="native_html",
        source_url="https://arxiv.org/abs/2608.20627v1",
        source_hash="sha256:" + "a" * 64,
        source_outline=(section,),
        reportable_outline=(section,),
        visual_manifest=(_table(),),
        all_visuals=(_table(),),
        formulas=(),
        excluded_section_ids=(),
        source_text="Kami mengusulkan metode baru.",
    )


def test_schema_helpers_build_gemini_dialect():
    schema = schema_object({"lines": schema_array({"type": "STRING"})}, ["lines"])
    assert schema["type"] == "OBJECT"
    assert schema["required"] == ["lines"]
    assert schema["properties"]["lines"]["type"] == "ARRAY"


def test_language_detector_flags_indonesian_and_english():
    assert is_indonesian_text("Metode ini menunjukkan hasil yang lebih baik pada data uji.")
    assert not is_indonesian_text("This method shows the best results across all datasets.")


def test_number_check_is_tolerant_to_thousands_separators():
    allowed = "Nilai 1{,}000 dan 2,5 serta 3000."
    assert number_in_text("1,000", allowed)
    assert number_in_text("1000", allowed)
    assert unsupported_numbers("Skor 99.9 muncul", allowed) == ["99.9"]


def test_build_paper_text_includes_sections_and_original_tables():
    paper_text, table_text = build_paper_text(_paper())

    assert "## Method" in paper_text
    assert "Kami mengusulkan metode baru." in paper_text
    assert "TABEL ASLI (dari HTML sumber)" in paper_text
    assert "83.00" in paper_text
    assert "TABLE 1: Hasil utama" in table_text
