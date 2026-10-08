"""Gate deterministik Format 09: struktur telaah, skor rubrik, dan angka FACT SHEET.

Modul ini memastikan tabel klaim konsisten dengan hitungan skor kode, seksi
telaah mematuhi aturan penanda, dan tidak ada angka di luar sumber.
"""

from __future__ import annotations

import re
from typing import Any

from compute_worker.service.report_formats.critical_review import (
    ANSWER_OPTIONS,
    FORMAT_VERSION,
    MAX_CLAIMS,
    MAX_OPEN_QUESTIONS,
    MAX_READER_NOTES,
    MY_NOTE_PREFIX,
    RUBRIC_CODES,
    RUBRIC_CODE_RE,
    SENTENCE_SPLIT_RE,
    VERDICT_SENTENCES,
    ParsedReview,
    score_answers,
    score_cell,
)
from compute_worker.service.report_formats.verification import unsupported_numbers

LIST_NUMBER_PREFIX_RE = re.compile(r"^\s*\d+[.)]\s+")


def review_structural_findings(parsed: ParsedReview) -> list[dict[str, str]]:
    """Mendeteksi pelanggaran struktur tabel, skor, dan seksi telaah."""

    findings: list[dict[str, str]] = []
    if not 1 <= len(parsed.rows) <= MAX_CLAIMS:
        findings.append(
            {"location": "table", "kind": "row_count", "detail": f"{len(parsed.rows)} klaim, harus 1-{MAX_CLAIMS}"}
        )
    for index, row in enumerate(parsed.rows, start=1):
        for code, value in zip(RUBRIC_CODES, row.answers):
            if value not in ANSWER_OPTIONS:
                findings.append(
                    {"location": f"klaim {index} {code}", "kind": "answer", "detail": f"'{value}' tidak dikenal"}
                )
        expected = score_cell(row.answers)
        if row.score != expected:
            findings.append(
                {"location": f"klaim {index}", "kind": "score", "detail": f"'{row.score}' harus '{expected}'"}
            )
        if not RUBRIC_CODE_RE.search(row.reason):
            findings.append(
                {"location": f"klaim {index}", "kind": "reason", "detail": "alasan harus menyebut kode rubrik"}
            )
    if not parsed.author_limits:
        findings.append({"location": "author_limits", "kind": "empty", "detail": "batas penulis kosong"})
    if len(parsed.reader_notes) > MAX_READER_NOTES:
        findings.append(
            {
                "location": "reader_notes",
                "kind": "count",
                "detail": f"{len(parsed.reader_notes)} catatan, maksimum {MAX_READER_NOTES}",
            }
        )
    for index, note in enumerate(parsed.reader_notes, start=1):
        if not note.startswith(MY_NOTE_PREFIX):
            findings.append(
                {"location": f"reader_notes {index}", "kind": "note_marker", "detail": "harus diawali [MY NOTE]"}
            )
        if not RUBRIC_CODE_RE.search(note):
            findings.append(
                {"location": f"reader_notes {index}", "kind": "note_rubric", "detail": "harus menyebut kode rubrik"}
            )
    if len(parsed.open_questions) > MAX_OPEN_QUESTIONS:
        findings.append(
            {
                "location": "open_questions",
                "kind": "count",
                "detail": f"{len(parsed.open_questions)} pertanyaan, maksimum {MAX_OPEN_QUESTIONS}",
            }
        )
    for index, question in enumerate(parsed.open_questions, start=1):
        if not question.rstrip().endswith("?"):
            findings.append(
                {"location": f"open_questions {index}", "kind": "question", "detail": "harus diakhiri tanda tanya"}
            )
    sentences = [sentence for sentence in SENTENCE_SPLIT_RE.split(parsed.verdict.strip()) if sentence.strip()]
    if len(sentences) != VERDICT_SENTENCES:
        findings.append(
            {
                "location": "verdict",
                "kind": "sentence_count",
                "detail": f"{len(sentences)} kalimat, harus {VERDICT_SENTENCES}",
            }
        )
    for index, sentence in enumerate(sentences, start=1):
        if not sentence.strip().startswith(MY_NOTE_PREFIX):
            findings.append(
                {"location": f"verdict {index}", "kind": "verdict_marker", "detail": "setiap kalimat harus [MY NOTE]"}
            )
    return findings


def review_number_findings(text: str, allowed_text: str) -> list[dict[str, str]]:
    """Mendeteksi angka keluaran yang tidak ada di FACT SHEET."""

    content_lines = [
        LIST_NUMBER_PREFIX_RE.sub("", line)
        for line in text.splitlines()
        if not line.strip().startswith("#")
    ]
    return [
        {"number": token, "detail": "angka tidak ada di FACT SHEET"}
        for token in unsupported_numbers("\n".join(content_lines), allowed_text)
    ]


def build_critical_review_gate(
    parsed: ParsedReview, text: str, allowed_text: str
) -> dict[str, Any]:
    """Menyusun payload gate akhir Format 09 beserta skor per klaim."""

    score_percentages = " ".join(str(score_answers(row.answers)[0]) for row in parsed.rows)
    structural = review_structural_findings(parsed)
    numbers = review_number_findings(text, f"{allowed_text} 1000 {score_percentages}")
    return {
        "version": FORMAT_VERSION,
        "passed": not structural and not numbers,
        "findings": structural,
        "number_findings": numbers,
        "row_count": len(parsed.rows),
        "scores": [score_cell(row.answers) for row in parsed.rows],
    }
