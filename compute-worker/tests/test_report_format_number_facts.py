"""Pengujian kontrak, validator, parser, prompt, dan gate Format 07."""

from __future__ import annotations

import json

import pytest

from compute_worker.service.report_formats.errors import SchemaValidationError
from compute_worker.service.report_formats.number_facts import (
    ALLOWED_CONTEXTS,
    FORMAT_ID,
    SECTION_HEADINGS,
    NumberFactsFormatGateError,
    NumberRow,
    NumberSection,
    assemble_markdown,
    inject_missing_rows,
    parse_number_facts_markdown,
    render_sections_markdown,
    validate_rows,
    validate_rules,
    validate_sections,
)
from compute_worker.service.report_formats.number_facts_prompts import rows_prompt, sections_prompt
from compute_worker.service.report_formats.number_facts_verify import (
    build_number_facts_gate,
    count_value_cells,
    missing_row_number_findings,
    number_facts_structural_findings,
    unsupported_output_number_findings,
)


def _canonical_sections(value: str = "83.00") -> list[NumberSection]:
    return [
        NumberSection(heading=heading, headers=("Item", "Nilai"), rows=(("akurasi", value),))
        for heading in SECTION_HEADINGS
    ]


def _canonical_rows(value: str = "83.00") -> list[NumberRow]:
    return [NumberRow(context="main-results", item="akurasi", value=value, where="Table 1")]


def test_format_identity_is_stable() -> None:
    assert FORMAT_ID == "number_facts_v1"
    assert len(SECTION_HEADINGS) == 6
    assert SECTION_HEADINGS[0] == "1. Spesifikasi data"
    assert SECTION_HEADINGS[-1] == "6. Eksperimen tambahan"
    assert ALLOWED_CONTEXTS[0] == "data"


def test_validate_rules_accepts_and_rejects() -> None:
    assert validate_rules({"rules": ["METRICS: akurasi 83.00"]}) == {"rules": ["METRICS: akurasi 83.00"]}
    with pytest.raises(SchemaValidationError, match="1-30"):
        validate_rules({"rules": []})
    with pytest.raises(SchemaValidationError, match="string"):
        validate_rules({"rules": [1]})


def test_validate_rows_accepts_and_rejects() -> None:
    payload = {
        "rows": [
            {"context": "data", "item": "trace", "value": "300", "where": "Table 1"},
            {"context": "Settings", "item": "temperature", "value": "0", "where": "Section 5"},
        ]
    }
    normalized = validate_rows(payload)
    assert normalized["rows"][1]["context"] == "settings"
    with pytest.raises(SchemaValidationError, match="context"):
        validate_rows({"rows": [{"context": "foo", "item": "x", "value": "1", "where": "t"}]})
    with pytest.raises(SchemaValidationError, match="1-500"):
        validate_rows({"rows": []})


def test_validate_sections_accepts_and_rejects() -> None:
    payload = {
        "sections": [
            {"heading": f"**{section.heading}**", "headers": ["Item", "Nilai"], "rows": [["akurasi", "83.00"]]}
            for section in _canonical_sections()
        ]
    }
    normalized = validate_sections(payload)
    assert [section["heading"] for section in normalized["sections"]] == list(SECTION_HEADINGS)

    plain = json.loads(json.dumps(payload))
    plain["sections"][1]["heading"] = "Pengaturan"
    assert validate_sections(plain)["sections"][1]["heading"] == "2. Pengaturan"

    swapped = payload["sections"][:]
    swapped[1], swapped[0] = swapped[0], swapped[1]
    with pytest.raises(SchemaValidationError, match="bagian 1"):
        validate_sections({"sections": swapped})

    bad_width = json.loads(json.dumps(payload))
    bad_width["sections"][0]["rows"] = [["hanya satu sel"]]
    with pytest.raises(SchemaValidationError, match="2 sel"):
        validate_sections(bad_width)


def test_render_parse_round_trip_and_errors() -> None:
    sections = _canonical_sections()
    sections[0] = NumberSection(
        heading=SECTION_HEADINGS[0], headers=("Item", "Nilai"), rows=(("kiri | kanan", "83.00"),)
    )
    markdown = assemble_markdown(["METRICS: akurasi 83.00"], sections)
    rules, parsed = parse_number_facts_markdown(markdown)
    assert rules == ["METRICS: akurasi 83.00"]
    assert parsed == sections

    with pytest.raises(NumberFactsFormatGateError, match="ATURAN"):
        parse_number_facts_markdown("### 1. Spesifikasi data\n| a |\n|---|\n| b |")
    with pytest.raises(NumberFactsFormatGateError, match="urutan bagian"):
        parse_number_facts_markdown("### ATURAN DAN DEFINISI\n- a\n\n### 1. Spesifikasi data\n| a |\n|---|\n| b |")


def test_prompts_embed_inputs() -> None:
    _, rows_content, rows_schema = rows_prompt(paper_text="PAPER 83.00")
    assert "PAPER 83.00" in rows_content
    assert set(rows_schema["properties"]) == {"rows"}

    _, sections_content, _ = sections_prompt(rows=_canonical_rows(), paper_text="PAPER 83.00")
    assert "main-results" in sections_content
    assert "1. Spesifikasi data" in sections_content


def test_structural_findings_and_value_cells() -> None:
    assert number_facts_structural_findings(["aturan"], _canonical_sections()) == []
    findings = number_facts_structural_findings([], _canonical_sections())
    assert {"location": "ATURAN DAN DEFINISI", "kind": "empty", "detail": "aturan kosong"} in findings

    broken = _canonical_sections()
    broken[2] = NumberSection(heading=SECTION_HEADINGS[2], headers=("Item",), rows=(("a", "b"),))
    kinds = {finding["kind"] for finding in number_facts_structural_findings(["aturan"], broken)}
    assert "row_width" in kinds

    renamed = _canonical_sections()
    renamed[1] = NumberSection(heading="2. Salah", headers=("Item",), rows=(("a",),))
    assert any(
        finding["kind"] == "heading"
        for finding in number_facts_structural_findings(["aturan"], renamed)
    )

    markdown = render_sections_markdown(_canonical_sections())
    assert count_value_cells(markdown) == 6


def test_gate_detects_unsupported_and_missing_numbers() -> None:
    rows = _canonical_rows()
    sections = _canonical_sections(value="83.00")
    gate = build_number_facts_gate(["METRICS 83.00"], sections, rows, "hasil 83.00")
    assert gate["passed"] is True
    assert gate["value_cells"] == 6
    assert gate["row_count"] == 1

    invented = _canonical_sections(value="99.99")
    gate = build_number_facts_gate(["METRICS 83.00"], invented, rows, "hasil 83.00")
    assert gate["passed"] is False
    assert gate["number_findings"][0]["number"] == "99.99"

    assert unsupported_output_number_findings("angka 99.99", "hasil 83.00") == [
        {"number": "99.99", "detail": "angka tidak ada di FACT SHEET atau teks tabel asli"}
    ]

    missing_rows = [NumberRow(context="main-results", item="F1", value="42.67", where="Table 2")]
    missing = missing_row_number_findings(missing_rows, "hasil 83.00", "hasil 83.00 dan 42.67")
    assert missing == [{"row": "1", "number": "42.67", "detail": "nilai 'F1' tidak muncul di keluaran"}]


def test_inject_missing_rows_appends_aligned_row() -> None:
    sections = _canonical_sections()
    sections[2] = NumberSection(
        heading=SECTION_HEADINGS[2],
        headers=("Dataset", "Metrik", "Nilai"),
        rows=(("ETTh1", "MSE", "0.449"),),
    )
    rows = [NumberRow(context="main-results", item="average MSE reduction", value="14.6%", where="Abstract")]
    findings = [{"row": "1", "number": "14.6", "detail": "hilang"}]

    injected = inject_missing_rows(sections, rows, findings)

    assert injected[2].headers == ("Dataset", "Metrik", "Nilai")
    assert injected[2].rows[-1] == ("average MSE reduction", "14.6%", "-")
    assert injected[0] == sections[0]
    assert len(injected[1].rows) == len(sections[1].rows)


def test_inject_missing_rows_is_noop_without_findings() -> None:
    sections = _canonical_sections()
    assert inject_missing_rows(sections, _canonical_rows(), []) == list(sections)


def test_inject_missing_rows_handles_single_column_section() -> None:
    sections = _canonical_sections()
    sections[1] = NumberSection(heading=SECTION_HEADINGS[1], headers=("Ringkasan",), rows=(("seed",),))
    rows = [NumberRow(context="settings", item="Kernel seeds", value="0-2", where="Section 4")]

    injected = inject_missing_rows(sections, rows, [{"row": "1", "number": "0", "detail": "hilang"}])

    assert injected[1].rows[-1] == ("Kernel seeds: 0-2",)


def test_inject_missing_rows_deduplicates_and_ignores_invalid_findings() -> None:
    sections = _canonical_sections()
    rows = [NumberRow(context="main-results", item="akurasi", value="83.00", where="Table 1")]

    injected = inject_missing_rows(
        sections,
        rows,
        [
            {"row": "1", "number": "83", "detail": "hilang"},
            {"row": "1", "number": "00", "detail": "hilang"},
            {"row": "9", "number": "99", "detail": "hilang"},
            {"row": "x", "number": "99", "detail": "hilang"},
        ],
    )

    assert len(injected[2].rows) == len(sections[2].rows) + 1
    assert injected[2].rows[-1] == ("akurasi", "83.00")
