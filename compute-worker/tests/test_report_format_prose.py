"""Pengujian kontrak, validator, parser, dan gate Format Prose Summary."""

from __future__ import annotations

import pytest

from compute_worker.service.report_formats.errors import SchemaValidationError
from compute_worker.service.report_formats.prose import (
    FORMAT_ID,
    PARAGRAPH_LABELS,
    ProseParagraph,
    assemble_markdown,
    parse_prose_markdown,
    prose_findings,
    validate_outline,
    validate_prose,
    validate_prose_part,
)

INDONESIAN_FILLER = ("adalah", "kata", "yang", "dan", "ini", "untuk")


def _paragraph_text(words: int = 100, number: str | None = None) -> str:
    body = [INDONESIAN_FILLER[index % len(INDONESIAN_FILLER)] for index in range(words - (1 if number else 0))]
    if number:
        body.append(number)
    return " ".join(body)


def _paragraphs(number: str | None = None) -> list[ProseParagraph]:
    return [ProseParagraph(label=label, text=_paragraph_text(100, number)) for label in PARAGRAPH_LABELS]


def _outline_payload() -> dict[str, object]:
    return {
        "paragraphs": [
            {"heading": f"Heading {index}", "key_points": ["a", "b", "c"]}
            for index in range(1, 6)
        ]
    }


def test_format_identity_is_stable() -> None:
    assert FORMAT_ID == "prose_summary_v1"
    assert len(PARAGRAPH_LABELS) == 5


def test_validate_outline_accepts_and_rejects() -> None:
    assert validate_outline(_outline_payload())["paragraphs"][0]["heading"] == "Heading 1"
    with pytest.raises(SchemaValidationError, match="tepat 5"):
        validate_outline({"paragraphs": []})
    with pytest.raises(SchemaValidationError, match="3-5"):
        validate_outline(
            {"paragraphs": [{"heading": "h", "key_points": []} for _ in range(5)]}
        )


def test_validate_prose_normalizes_label_and_strips_bold() -> None:
    payload = {
        "paragraphs": [
            {"label": f"{index + 1}. {label}", "text": f"**{label}.** {_paragraph_text(90)}"}
            for index, label in enumerate(PARAGRAPH_LABELS)
        ]
    }
    normalized = validate_prose(payload)
    assert [item["label"] for item in normalized["paragraphs"]] == list(PARAGRAPH_LABELS)
    assert "**" not in normalized["paragraphs"][0]["text"]
    with pytest.raises(SchemaValidationError, match="label"):
        validate_prose({"paragraphs": [{"label": "Salah", "text": "x"} for _ in PARAGRAPH_LABELS]})


def test_validate_prose_part_checks_expected_labels() -> None:
    validator = validate_prose_part(PARAGRAPH_LABELS[3:])
    payload = {
        "paragraphs": [
            {"label": PARAGRAPH_LABELS[3], "text": _paragraph_text(90)},
            {"label": PARAGRAPH_LABELS[4], "text": _paragraph_text(90)},
        ]
    }
    assert len(validator(payload)["paragraphs"]) == 2
    with pytest.raises(SchemaValidationError, match="tepat 2"):
        validator({"paragraphs": [{"label": PARAGRAPH_LABELS[3], "text": "x"}]})


def test_parse_prose_markdown_round_trip_and_fallback() -> None:
    paragraphs = _paragraphs()
    markdown = assemble_markdown(paragraphs)
    parsed = parse_prose_markdown(markdown)
    assert parsed == paragraphs

    fallback = parse_prose_markdown("\n\n".join(paragraph.text for paragraph in paragraphs))
    assert [paragraph.label for paragraph in fallback] == list(PARAGRAPH_LABELS)


def test_prose_findings_detects_structure_language_and_numbers() -> None:
    paper_text = "Hasil utama 83.00 pada Table 2."
    good = prose_findings(_paragraphs("83.00"), paper_text)
    assert good["passed"] is True
    assert good["number_findings"] == []

    short = [ProseParagraph(label=PARAGRAPH_LABELS[0], text="pendek sekali")]
    findings = prose_findings(short, paper_text)
    assert findings["passed"] is False
    kinds = {finding["kind"] for finding in findings["findings"]}
    assert "count" in kinds
    assert "word_count" not in kinds

    invented = prose_findings(_paragraphs("99.99"), paper_text)
    assert invented["passed"] is False
    assert invented["number_findings"][0]["number"] == "99.99"
