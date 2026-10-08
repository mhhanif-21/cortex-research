"""Pengujian kontrak, parser, dan gate Format 03."""

from __future__ import annotations

import pytest

from compute_worker.service.report_formats.errors import SchemaValidationError
from compute_worker.service.report_formats.matrix import (
    FORMAT_ID,
    MATRIX_ASPECTS,
    MatrixFormatGateError,
    matrix_findings,
    parse_aspect_lines,
    parse_matrix_markdown,
    render_matrix_markdown,
    validate_aspect_lines,
    validate_note,
)

PAPER_TEXT = "PAPER: hasil 83.00 pada Table 2.\n"


def _lines(content: str = "Isi aspek 83.00") -> list[str]:
    return [f"{aspect} | {content}" for aspect in MATRIX_ASPECTS]


def _rows(content: str = "Isi aspek 83.00"):
    return parse_aspect_lines(_lines(content))


def test_format_identity_is_stable() -> None:
    assert FORMAT_ID == "aspect_matrix_v1"
    assert len(MATRIX_ASPECTS) == 19
    assert MATRIX_ASPECTS[0] == "Latar"


def test_validate_aspect_lines_accepts_and_rejects() -> None:
    assert len(validate_aspect_lines({"lines": _lines()})["lines"]) == 19
    with pytest.raises(SchemaValidationError, match="19 baris"):
        validate_aspect_lines({"lines": _lines()[:5]})
    with pytest.raises(SchemaValidationError, match="pemisah"):
        validate_aspect_lines({"lines": ["tanpa pipa"] * 19})


def test_validate_note_requires_text() -> None:
    assert validate_note({"note": "[MY NOTE] sampel kecil"})["note"] == "[MY NOTE] sampel kecil"
    with pytest.raises(SchemaValidationError, match="tidak kosong"):
        validate_note({"note": "   "})


def test_render_parse_round_trip() -> None:
    markdown = render_matrix_markdown(_rows(), "[MY NOTE] sampel kecil")
    rows, note = parse_matrix_markdown(markdown)
    assert len(rows) == 19
    assert rows[0].aspect == "Latar"
    assert note == "[MY NOTE] sampel kecil"

    with pytest.raises(MatrixFormatGateError, match="2 sel"):
        parse_matrix_markdown("| hanya satu |\n")


def test_matrix_findings_pass_and_failures() -> None:
    good = matrix_findings(_rows(), "[MY NOTE] sampel kecil", PAPER_TEXT)
    assert good["passed"] is True
    assert good["row_count"] == 19

    reordered = _rows()
    reordered[0], reordered[1] = reordered[1], reordered[0]
    order_gate = matrix_findings(reordered, "[MY NOTE] sampel kecil", PAPER_TEXT)
    assert any(finding["kind"] == "order" for finding in order_gate["findings"])

    marker_gate = matrix_findings(_rows(), "catatan tanpa penanda", PAPER_TEXT)
    assert any(finding["kind"] == "marker" for finding in marker_gate["findings"])

    number_gate = matrix_findings(_rows("Isi 99.99"), "[MY NOTE] sampel kecil", PAPER_TEXT)
    assert number_gate["passed"] is False
    assert number_gate["number_findings"][0]["number"] == "99.99"
