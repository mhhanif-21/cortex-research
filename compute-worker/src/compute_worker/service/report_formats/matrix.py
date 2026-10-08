"""Kontrak, prompt, validator, dan gate deterministik Format 03 (Tabel Matriks Aspek).

Format ini mengisi 19 aspek tetap lalu menambahkan satu baris "Catatan saya"
langsung dari PAPER_TEXT sesuai docs/other-format/03_tabel_matriks_aspek.md.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Mapping, Sequence

from compute_worker.service.report_formats.errors import (
    ReportFormatError,
    SchemaValidationError,
)
from compute_worker.service.report_formats.number_check import unsupported_numbers
from compute_worker.service.report_formats.paper_text import format_system_instruction
from compute_worker.service.report_formats.schema import schema_array, schema_object

PIPELINE_VERSION = "aspect_matrix_v1"
FORMAT_ID = PIPELINE_VERSION
FORMAT_NAME = "Aspect Matrix"
FORMAT_VERSION = "report-format-aspect-matrix@1.0"

MATRIX_ASPECTS: tuple[str, ...] = (
    "Latar",
    "Masalah",
    "Celah pada riset sebelumnya",
    "Teori atau dasar",
    "Kontribusi",
    "Komponen metode",
    "Alur metode",
    "Aturan keputusan",
    "Biaya",
    "Data",
    "Model dan pengaturan",
    "Baseline",
    "Metrik",
    "Hasil utama",
    "Tren atau alasan hasil",
    "Ablasi atau eksperimen tambahan",
    "Contoh kerja",
    "Kesimpulan",
    "Batas dan pekerjaan lanjutan (menurut penulis)",
)
NOTE_LABEL = "Catatan saya"
NOT_STATED = "NOT STATED"
MY_NOTE_PREFIX = "[MY NOTE]"
TABLE_HEADER = "| Aspek | Isi |"
TABLE_SEPARATOR = "|---|---|"
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
TABLE_ROW_RE = re.compile(r"^\|.*\|$")
TABLE_SEPARATOR_RE = re.compile(r"^\|[\s:\-|]+\|$")

ASPECTS_TEMPLATE = """Fill each ASPECT below using only the PAPER TEXT.
Write "NOT STATED" if the PAPER TEXT has nothing for it.
Write the content in Indonesian (keep technical terms, model names, dataset names, and metric names in English).
Output one line per aspect in the form: ASPECT | content
Return JSON with exactly one key "lines": a list of 19 strings in that form, in the exact ASPECT order.

ASPECTS (use exactly these names, in this order):
{aspects}

PAPER TEXT:
{{PAPER_TEXT}}"""

NOTE_TEMPLATE = """Convert the LINES into a Markdown table with header "| Aspek | Isi |".
Keep the order and wording. Then add ONE final row "Catatan saya" that starts with [MY NOTE] and lists
at most 3 limitations (for example small sample size, single model family, no statistical test) ONLY if the
facts in the LINES or in the PAPER TEXT show them. Otherwise write "NOT STATED".
Write the Catatan saya content in Indonesian.
Return JSON with exactly one key "note": the final row content (starting with [MY NOTE] or exactly "NOT STATED").

LINES:
{{LINES}}

PAPER TEXT:
{{PAPER_TEXT}}"""

LINES_SCHEMA = schema_object({"lines": schema_array({"type": "STRING"})}, ["lines"])
NOTE_SCHEMA = schema_object({"note": {"type": "STRING"}}, ["note"])


class MatrixFormatGateError(ReportFormatError):
    """Error gate akhir ketika Format 03 melanggar struktur atau angka PAPER_TEXT."""


@dataclass(frozen=True)
class MatrixRow:
    """Satu baris matriks aspek beserta isi selnya."""

    aspect: str
    content: str


def _require_mapping(payload: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(payload, Mapping):
        raise SchemaValidationError(f"{label} harus berupa object JSON")
    return payload


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SchemaValidationError(f"{label} harus string tidak kosong")
    return " ".join(value.split())


def validate_aspect_lines(payload: Any) -> dict[str, Any]:
    """Memvalidasi daftar 19 baris aspek dalam bentuk ASPECT | content."""

    source = _require_mapping(payload, "aspek Format 03")
    lines = source.get("lines")
    if not isinstance(lines, list) or len(lines) != len(MATRIX_ASPECTS):
        raise SchemaValidationError(f"aspek Format 03 harus memuat {len(MATRIX_ASPECTS)} baris")
    normalized = [_require_text(item, "baris aspek") for item in lines]
    if any("|" not in item for item in normalized):
        raise SchemaValidationError("setiap baris aspek harus memuat pemisah '|'")
    return {"lines": normalized}


def validate_note(payload: Any) -> dict[str, Any]:
    """Memvalidasi isi baris Catatan saya."""

    source = _require_mapping(payload, "catatan Format 03")
    return {"note": _require_text(source.get("note"), "catatan Format 03")}


def parse_aspect_lines(lines: Sequence[str]) -> list[MatrixRow]:
    """Memecah baris ASPECT | content menjadi pasangan aspek dan isi."""

    rows: list[MatrixRow] = []
    for line in lines:
        aspect, _, content = line.partition("|")
        rows.append(MatrixRow(aspect=" ".join(aspect.split()), content=" ".join(content.split())))
    return rows


def render_matrix_markdown(rows: Sequence[MatrixRow], note: str) -> str:
    """Merender tabel matriks beserta baris Catatan saya secara deterministik."""

    lines = [TABLE_HEADER, TABLE_SEPARATOR]
    for row in [*rows, MatrixRow(aspect=NOTE_LABEL, content=note)]:
        aspect = row.aspect.replace("|", "\\|")
        content = row.content.replace("|", "\\|")
        lines.append(f"| {aspect} | {content} |")
    return "\n".join(lines).rstrip() + "\n"


def parse_matrix_markdown(text: str) -> tuple[list[MatrixRow], str]:
    """Memecah fixed_output V kembali menjadi baris matriks dan catatan."""

    rows: list[MatrixRow] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not TABLE_ROW_RE.match(line) or TABLE_SEPARATOR_RE.match(line):
            continue
        if line == TABLE_HEADER:
            continue
        cells = [cell.strip().replace("\\|", "|") for cell in CELL_SPLIT_RE.split(line[1:-1])]
        if len(cells) != 2:
            raise MatrixFormatGateError(f"baris matriks harus 2 sel: {line}")
        rows.append(MatrixRow(aspect=cells[0], content=cells[1]))
    note = rows[-1].content if rows and rows[-1].aspect == NOTE_LABEL else ""
    return rows[:-1] if rows and rows[-1].aspect == NOTE_LABEL else rows, note


def matrix_findings(rows: Sequence[MatrixRow], note: str, paper_text: str) -> dict[str, Any]:
    """Mengumpulkan pelanggaran deterministik Format 03 pada tabel final."""

    findings: list[dict[str, str]] = []
    if len(rows) != len(MATRIX_ASPECTS):
        findings.append(
            {"location": "rows", "kind": "count", "detail": f"{len(rows)} baris, harus {len(MATRIX_ASPECTS)}"}
        )
    for index, aspect in enumerate(MATRIX_ASPECTS):
        if index >= len(rows):
            break
        if rows[index].aspect != aspect:
            findings.append(
                {"location": f"baris {index + 1}", "kind": "order", "detail": f"harus '{aspect}'"}
            )
    if not note:
        findings.append({"location": NOTE_LABEL, "kind": "missing", "detail": "baris Catatan saya tidak ada"})
    elif note != NOT_STATED and not note.startswith(MY_NOTE_PREFIX):
        findings.append(
            {"location": NOTE_LABEL, "kind": "marker", "detail": "harus diawali [MY NOTE] atau NOT STATED"}
        )
    markdown = render_matrix_markdown(rows, note)
    number_findings = [
        {"number": token, "detail": "angka tidak ada di PAPER TEXT"}
        for token in unsupported_numbers(markdown, paper_text)
    ]
    return {
        "version": FORMAT_VERSION,
        "passed": not findings and not number_findings,
        "findings": findings,
        "number_findings": number_findings,
        "row_count": len(rows),
    }


def aspects_prompt(paper_text: str) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 1 Format 03 (isi tiap aspek)."""

    aspects = "; ".join(MATRIX_ASPECTS)
    user_content = ASPECTS_TEMPLATE.replace("{aspects}", aspects).replace("{{PAPER_TEXT}}", paper_text.strip())
    return format_system_instruction(), user_content, LINES_SCHEMA


def note_prompt(lines: Sequence[str], paper_text: str) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 2 Format 03 (tabel dan baris Catatan saya)."""

    serialized = json.dumps({"lines": list(lines)}, ensure_ascii=False, indent=2)
    user_content = (
        NOTE_TEMPLATE.replace("{{LINES}}", serialized).replace("{{PAPER_TEXT}}", paper_text.strip())
    )
    return format_system_instruction(), user_content, NOTE_SCHEMA
