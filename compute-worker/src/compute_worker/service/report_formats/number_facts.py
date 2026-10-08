"""Kontrak, validator, renderer, dan parser Format 07 (Lembar Fakta dan Angka).

Format ini menyalin seluruh angka paper beserta aturan dan definisinya dari
PAPER_TEXT sesuai docs/other-format/07_lembar_fakta_angka.md.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from compute_worker.service.report_formats.errors import (
    ReportFormatError,
    SchemaValidationError,
)
from compute_worker.service.report_formats.schema import schema_array, schema_object

PIPELINE_VERSION = "number_facts_v1"
FORMAT_ID = PIPELINE_VERSION
FORMAT_NAME = "Number Facts"
FORMAT_VERSION = "report-format-number-facts@1.0"

RULES_HEADING = "ATURAN DAN DEFINISI"
SECTION_HEADINGS: tuple[str, ...] = (
    "1. Spesifikasi data",
    "2. Pengaturan",
    "3. Hasil utama",
    "4. Ablasi",
    "5. Satu tahap vs dua tahap",
    "6. Eksperimen tambahan",
)
SECTION_NAMES: tuple[str, ...] = tuple(heading.split(". ", 1)[1] for heading in SECTION_HEADINGS)
ALLOWED_CONTEXTS: tuple[str, ...] = (
    "data",
    "settings",
    "main-results",
    "ablation",
    "one-vs-two-stage",
    "extra-experiments",
)
MAX_RULE_COUNT = 30
MAX_ROW_COUNT = 500
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
TABLE_HEADING_RE = re.compile(r"^###\s+(.+)$")
TABLE_SEPARATOR_RE = re.compile(r"^\|[\s:\-|]+\|$")


class NumberFactsFormatGateError(ReportFormatError):
    """Error gate akhir ketika Format 07 melanggar struktur atau angka sumber."""


@dataclass(frozen=True)
class NumberRow:
    """Satu baris angka: konteks, item, nilai, dan lokasi asalnya."""

    context: str
    item: str
    value: str
    where: str


@dataclass(frozen=True)
class NumberSection:
    """Satu tabel bagian Format 07 beserta header dan barisnya."""

    heading: str
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


RULES_SCHEMA = schema_object({"rules": schema_array({"type": "STRING"})}, ["rules"])
ROW_SCHEMA = schema_object(
    {
        "context": {"type": "STRING"},
        "item": {"type": "STRING"},
        "value": {"type": "STRING"},
        "where": {"type": "STRING"},
    },
    ["context", "item", "value", "where"],
)
ROWS_SCHEMA = schema_object({"rows": schema_array(ROW_SCHEMA)}, ["rows"])
SECTION_SCHEMA = schema_object(
    {
        "heading": {"type": "STRING"},
        "headers": schema_array({"type": "STRING"}),
        "rows": schema_array(schema_array({"type": "STRING"})),
    },
    ["heading", "headers", "rows"],
)
SECTIONS_SCHEMA = schema_object({"sections": schema_array(SECTION_SCHEMA)}, ["sections"])


def _require_mapping(payload: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(payload, Mapping):
        raise SchemaValidationError(f"{label} harus berupa object JSON")
    return payload


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SchemaValidationError(f"{label} harus string tidak kosong")
    return " ".join(value.split())


def validate_rules(payload: Any) -> dict[str, Any]:
    """Memvalidasi daftar butir ATURAN DAN DEFINISI."""

    source = _require_mapping(payload, "aturan Format 07")
    rules = source.get("rules")
    if not isinstance(rules, list) or not 1 <= len(rules) <= MAX_RULE_COUNT:
        raise SchemaValidationError(f"aturan Format 07 harus memuat 1-{MAX_RULE_COUNT} butir")
    return {"rules": [_require_text(item, "butir aturan") for item in rules]}


def validate_row(payload: Any) -> dict[str, str]:
    """Memvalidasi satu baris angka beserta konteks dan lokasinya."""

    entry = _require_mapping(payload, "baris angka Format 07")
    context = _require_text(entry.get("context"), "baris angka context").strip().lower()
    if context not in ALLOWED_CONTEXTS:
        raise SchemaValidationError(f"context '{context}' tidak dikenal pada baris angka")
    return {
        "context": context,
        "item": _require_text(entry.get("item"), "baris angka item"),
        "value": _require_text(entry.get("value"), "baris angka value"),
        "where": _require_text(entry.get("where"), "baris angka where"),
    }


def validate_rows(payload: Any) -> dict[str, Any]:
    """Memvalidasi daftar baris angka beserta konteks dan lokasinya."""

    source = _require_mapping(payload, "baris angka Format 07")
    rows = source.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROW_COUNT:
        raise SchemaValidationError(f"baris angka Format 07 harus memuat 1-{MAX_ROW_COUNT} baris")
    return {"rows": [validate_row(item) for item in rows]}


def normalize_section_heading(value: str) -> str:
    """Menormalkan judul bagian menjadi teks kanonik bernomor."""

    cleaned = re.sub(r"^(\d+)[.)]\s*", "", value.strip().strip("*").strip()).strip()
    for index, name in enumerate(SECTION_NAMES, start=1):
        if cleaned.casefold() == name.casefold():
            return f"{index}. {name}"
    return cleaned


def validate_sections(payload: Any) -> dict[str, Any]:
    """Memvalidasi enam tabel bagian beserta header dan barisnya."""

    source = _require_mapping(payload, "bagian Format 07")
    sections = source.get("sections")
    if not isinstance(sections, list) or len(sections) != len(SECTION_HEADINGS):
        raise SchemaValidationError(f"Format 07 harus memuat {len(SECTION_HEADINGS)} bagian")
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(sections, start=1):
        entry = _require_mapping(item, f"bagian {index}")
        heading = _require_text(entry.get("heading"), f"bagian {index} heading")
        expected = SECTION_HEADINGS[index - 1]
        if normalize_section_heading(heading) != expected:
            raise SchemaValidationError(f"bagian {index} harus berjudul '{expected}'")
        headers = entry.get("headers")
        if not isinstance(headers, list) or not headers:
            raise SchemaValidationError(f"bagian {index} harus memuat header kolom")
        header_cells = [_require_text(cell, f"bagian {index} header") for cell in headers]
        rows = entry.get("rows")
        if not isinstance(rows, list) or not rows:
            raise SchemaValidationError(f"bagian {index} harus memuat minimal satu baris")
        data_rows: list[list[str]] = []
        for row_index, row in enumerate(rows, start=1):
            if not isinstance(row, list) or len(row) != len(header_cells):
                raise SchemaValidationError(
                    f"bagian {index} baris {row_index} harus memuat {len(header_cells)} sel"
                )
            data_rows.append([_require_text(cell, f"bagian {index} baris {row_index}") for cell in row])
        normalized.append({"heading": expected, "headers": header_cells, "rows": data_rows})
    return {"sections": normalized}


CONTEXT_SECTION_INDEX: dict[str, int] = {
    context: index for index, context in enumerate(ALLOWED_CONTEXTS)
}


def _injected_row(section: NumberSection, row: NumberRow) -> tuple[str, ...]:
    """Menyusun satu baris sisipan yang selaras dengan lebar header bagian."""

    if len(section.headers) == 1:
        return (f"{row.item}: {row.value}",)
    return (row.item, row.value, *["-"] * (len(section.headers) - 2))


def inject_missing_rows(
    sections: Sequence[NumberSection],
    rows: Sequence[NumberRow],
    missing_findings: Sequence[Mapping[str, str]],
) -> list[NumberSection]:
    """Menyisipkan nilai baris yang hilang ke bagian konteksnya secara deterministik."""

    grouped: dict[int, list[NumberRow]] = {}
    seen: set[int] = set()
    for finding in missing_findings:
        raw_index = str(finding.get("row", "")).strip()
        if not raw_index.isdigit():
            continue
        row_index = int(raw_index) - 1
        if row_index in seen or not 0 <= row_index < len(rows):
            continue
        seen.add(row_index)
        row = rows[row_index]
        grouped.setdefault(CONTEXT_SECTION_INDEX.get(row.context, 0), []).append(row)
    if not grouped:
        return list(sections)
    injected: list[NumberSection] = []
    for index, section in enumerate(sections):
        extra = grouped.get(index, [])
        if not extra:
            injected.append(section)
            continue
        appended = [*section.rows, *(_injected_row(section, row) for row in extra)]
        injected.append(NumberSection(heading=section.heading, headers=section.headers, rows=tuple(appended)))
    return injected


def _escape_cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def render_rules_markdown(rules: Sequence[str]) -> str:
    """Merender aturan dan definisi sebagai daftar butir Markdown."""

    lines = [f"### {RULES_HEADING}", *(f"- {_escape_cell(rule)}" for rule in rules)]
    return "\n".join(lines)


def render_sections_markdown(sections: Sequence[NumberSection]) -> str:
    """Merender enam tabel bagian secara deterministik."""

    blocks: list[str] = []
    for section in sections:
        lines = [f"### {section.heading}"]
        lines.append("| " + " | ".join(_escape_cell(header) for header in section.headers) + " |")
        lines.append("|" + "---|" * len(section.headers))
        for row in section.rows:
            lines.append("| " + " | ".join(_escape_cell(cell) for cell in row) + " |")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def assemble_markdown(rules: Sequence[str], sections: Sequence[NumberSection]) -> str:
    """Menyusun Markdown final Format 07: aturan lalu enam tabel bagian."""

    return render_rules_markdown(rules) + "\n\n" + render_sections_markdown(sections) + "\n"


def split_table_row(line: str) -> list[str]:
    """Memecah satu baris tabel Markdown menjadi sel tanpa pipa escape."""

    if not line.startswith("|") or not line.endswith("|"):
        raise NumberFactsFormatGateError(f"baris tabel tidak valid: {line}")
    return [cell.strip().replace("\\|", "|") for cell in CELL_SPLIT_RE.split(line[1:-1])]


def parse_number_facts_markdown(text: str) -> tuple[list[str], list[NumberSection]]:
    """Memecah fixed_output V kembali menjadi aturan dan enam tabel bagian."""

    rules: list[str] = []
    sections: list[NumberSection] = []
    current_heading = ""
    current_lines: list[str] = []

    def flush() -> None:
        if current_heading == RULES_HEADING:
            rules.extend(
                line[2:].strip().replace("\\|", "|")
                for line in current_lines
                if line.startswith("- ")
            )
        elif current_heading:
            table_lines = [line for line in current_lines if line.strip().startswith("|")]
            if len(table_lines) < 3:
                raise NumberFactsFormatGateError(f"tabel bagian '{current_heading}' tidak lengkap")
            headers = tuple(split_table_row(table_lines[0].strip()))
            if not TABLE_SEPARATOR_RE.match(table_lines[1].strip()):
                raise NumberFactsFormatGateError(f"tabel bagian '{current_heading}' tanpa pemisah")
            rows = tuple(tuple(split_table_row(line.strip())) for line in table_lines[2:])
            sections.append(NumberSection(heading=current_heading, headers=headers, rows=rows))

    for raw_line in text.strip().splitlines():
        match = TABLE_HEADING_RE.match(raw_line.strip())
        if match:
            flush()
            current_heading = normalize_section_heading(match.group(1))
            current_lines = []
        elif current_heading:
            current_lines.append(raw_line.rstrip())
    flush()
    if not rules:
        raise NumberFactsFormatGateError("fixed_output tidak memuat ATURAN DAN DEFINISI")
    if [section.heading for section in sections] != list(SECTION_HEADINGS):
        raise NumberFactsFormatGateError(
            f"urutan bagian fixed_output tidak sesuai: {[section.heading for section in sections]}"
        )
    return rules, sections
