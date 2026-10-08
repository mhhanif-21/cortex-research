"""Prompt Format 07 (Lembar Fakta dan Angka) untuk seluruh tahap LLM.

Modul ini memisahkan template panjang dari modul kontrak agar setiap file tetap
di bawah batas baris dan mudah diuji secara terpisah.
"""

from __future__ import annotations

import json
from typing import Any, Sequence

from compute_worker.service.report_formats.number_facts import (
    NumberRow,
    ROWS_SCHEMA,
    RULES_SCHEMA,
    SECTIONS_SCHEMA,
)
from compute_worker.service.report_formats.paper_text import format_system_instruction

RULES_TEMPLATE = """From the PAPER TEXT write the section "ATURAN DAN DEFINISI".
Rules:
- First copy the rules and formulas exactly, one bullet per item, without paraphrasing formulas.
- Then add one bullet per metric in the form "name: meaning".
- Then add any data-labeling rules (for example how labels map to values).
- Use only the PAPER TEXT. Keep numbers exactly as written; write "NOT STATED" only when a whole part is empty.
- Write the bullets in Indonesian (keep formulas, numbers, model names, dataset names, and metric names exactly as written).
Return JSON with exactly one key "rules": a list of bullet strings without a leading dash.

PAPER TEXT:
{{PAPER_TEXT}}"""

ROWS_TEMPLATE = """Extract EVERY number from the PAPER TEXT that describes data size, settings, or results.
One row per number. Copy values exactly, including decimals and units. Do not calculate anything.
If the text is a table, produce one row per cell that has a number.
Return JSON with exactly one key "rows": each item has "context", "item", "value", and "where".
CONTEXT is one of: data, settings, main-results, ablation, one-vs-two-stage, extra-experiments.
WHERE is the table or section name.

PAPER TEXT:
{{PAPER_TEXT}}"""

SECTIONS_TEMPLATE = """Group the ROWS below into six tables, in this exact heading order:
1. Spesifikasi data; 2. Pengaturan; 3. Hasil utama; 4. Ablasi; 5. Satu tahap vs dua tahap; 6. Eksperimen tambahan.
Return JSON with exactly one key "sections": six objects with "heading" (exact heading text), "headers" (column names), and "rows" (list of rows aligned with the headers).
Rules: one table per section; columns = the conditions that appear in the ROWS; copy values exactly; write "-" for missing values; never invent or compute values; do not drop rows, every ROWS value must appear verbatim in some table; each section has at least one data row; if a section has no data, use one row with "NOT STATED"; write the heading and column names in Indonesian where natural, and keep every value exactly as written.

ROWS:
{{ROWS}}

PAPER TEXT:
{{PAPER_TEXT}}"""


def rules_prompt(paper_text: str) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 3 Format 07 (aturan dan definisi)."""

    user_content = RULES_TEMPLATE.replace("{{PAPER_TEXT}}", paper_text.strip())
    return format_system_instruction(), user_content, RULES_SCHEMA


def rows_prompt(paper_text: str) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 1 Format 07 (daftar baris angka)."""

    user_content = ROWS_TEMPLATE.replace("{{PAPER_TEXT}}", paper_text.strip())
    return format_system_instruction(), user_content, ROWS_SCHEMA


def sections_prompt(*, rows: Sequence[NumberRow], paper_text: str) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 2 Format 07 (pengelompokan tabel)."""

    serialized = json.dumps({"rows": [row.__dict__ for row in rows]}, ensure_ascii=False, indent=2)
    user_content = (
        SECTIONS_TEMPLATE.replace("{{ROWS}}", serialized).replace("{{PAPER_TEXT}}", paper_text.strip())
    )
    return format_system_instruction(), user_content, SECTIONS_SCHEMA
