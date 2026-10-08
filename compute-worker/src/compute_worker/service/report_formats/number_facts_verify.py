"""Gate deterministik Format 07: struktur bagian, angka sumber, dan rekonsiliasi.

Modul ini memastikan keluaran final hanya memuat angka yang ada di FACT SHEET
atau teks tabel asli, dan setiap nilai baris muncul di keluaran.
"""

from __future__ import annotations

from typing import Any, Sequence

from compute_worker.service.report_formats.number_check import find_number_tokens, number_in_text
from compute_worker.service.report_formats.number_facts import (
    FORMAT_VERSION,
    RULES_HEADING,
    SECTION_HEADINGS,
    NumberRow,
    NumberSection,
    assemble_markdown,
    split_table_row,
)
from compute_worker.service.report_formats.verification import unsupported_numbers

SEPARATOR_CHARS = frozenset("|-: ")


def number_facts_structural_findings(
    rules: Sequence[str], sections: Sequence[NumberSection]
) -> list[dict[str, str]]:
    """Mendeteksi pelanggaran struktur aturan dan tabel bagian final."""

    findings: list[dict[str, str]] = []
    if not rules:
        findings.append({"location": RULES_HEADING, "kind": "empty", "detail": "aturan kosong"})
    for index, rule in enumerate(rules, start=1):
        if not rule.strip():
            findings.append(
                {"location": f"{RULES_HEADING} butir {index}", "kind": "empty", "detail": "butir kosong"}
            )
    if len(sections) != len(SECTION_HEADINGS):
        findings.append(
            {
                "location": "sections",
                "kind": "section_count",
                "detail": f"{len(sections)} bagian, harus {len(SECTION_HEADINGS)}",
            }
        )
    for index, section in enumerate(sections):
        expected = SECTION_HEADINGS[index] if index < len(SECTION_HEADINGS) else ""
        if section.heading != expected:
            findings.append(
                {"location": section.heading, "kind": "heading", "detail": f"harus '{expected}'"}
            )
            continue
        if not section.headers:
            findings.append({"location": section.heading, "kind": "headers", "detail": "header kosong"})
            continue
        if not section.rows:
            findings.append({"location": section.heading, "kind": "rows", "detail": "tabel kosong"})
            continue
        for row_index, row in enumerate(section.rows, start=1):
            if len(row) != len(section.headers):
                findings.append(
                    {
                        "location": f"{section.heading} baris {row_index}",
                        "kind": "row_width",
                        "detail": f"{len(row)} sel, harus {len(section.headers)}",
                    }
                )
                continue
            for cell in row:
                if not cell.strip():
                    findings.append(
                        {"location": f"{section.heading} baris {row_index}", "kind": "empty_cell", "detail": "sel kosong"}
                    )
    return findings


def unsupported_output_number_findings(output_text: str, allowed_text: str) -> list[dict[str, str]]:
    """Mendeteksi angka keluaran yang tidak ada di FACT SHEET atau teks tabel asli."""

    content_lines = [
        line for line in output_text.splitlines() if not line.strip().startswith("#")
    ]
    return [
        {"number": token, "detail": "angka tidak ada di FACT SHEET atau teks tabel asli"}
        for token in unsupported_numbers("\n".join(content_lines), allowed_text)
    ]


def missing_row_number_findings(
    rows: Sequence[NumberRow], output_text: str, allowed_text: str
) -> list[dict[str, str]]:
    """Mendeteksi nilai baris yang sah namun tidak muncul di keluaran final."""

    findings: list[dict[str, str]] = []
    for index, row in enumerate(rows, start=1):
        for token in find_number_tokens(row.value):
            if number_in_text(token, allowed_text) and not number_in_text(token, output_text):
                findings.append(
                    {"row": str(index), "number": token, "detail": f"nilai '{row.item}' tidak muncul di keluaran"}
                )
    return findings


def count_value_cells(markdown: str) -> int:
    """Menghitung sel tabel keluaran yang memuat minimal satu angka."""

    count = 0
    in_data = False
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            in_data = False
            continue
        if in_data:
            for cell in split_table_row(line):
                if find_number_tokens(cell):
                    count += 1
        elif "-" in line and all(char in SEPARATOR_CHARS for char in line[1:-1]):
            in_data = True
    return count


def build_number_facts_gate(
    rules: Sequence[str],
    sections: Sequence[NumberSection],
    rows: Sequence[NumberRow],
    allowed_text: str,
) -> dict[str, Any]:
    """Menyusun payload gate akhir Format 07 beserta rekonsiliasi jumlah baris."""

    output_text = assemble_markdown(rules, sections)
    structural = number_facts_structural_findings(rules, sections)
    numbers = unsupported_output_number_findings(output_text, allowed_text)
    missing = missing_row_number_findings(rows, output_text, allowed_text)
    return {
        "version": FORMAT_VERSION,
        "passed": not structural and not numbers and not missing,
        "findings": structural,
        "number_findings": numbers,
        "missing_row_numbers": missing,
        "value_cells": count_value_cells(output_text),
        "row_count": len(rows),
        "section_row_counts": {section.heading: len(section.rows) for section in sections},
    }
