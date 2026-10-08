"""Kontrak, prompt, validator, dan gate deterministik Format 01 (Narasi Prosa).

Format ini menghasilkan lima paragraf prosa berbahasa Indonesia langsung dari
PAPER_TEXT sesuai docs/other-format/01_narasi_prosa.md.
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
from compute_worker.service.report_formats.language import is_indonesian_text
from compute_worker.service.report_formats.number_check import unsupported_numbers
from compute_worker.service.report_formats.paper_text import format_system_instruction
from compute_worker.service.report_formats.schema import schema_array, schema_object

PIPELINE_VERSION = "prose_summary_v1"
FORMAT_ID = PIPELINE_VERSION
FORMAT_NAME = "Prose Summary"
FORMAT_VERSION = "report-format-prose-summary@1.0"

MIN_KEY_POINTS = 3
MAX_KEY_POINTS = 5

PARAGRAPH_LABELS: tuple[str, ...] = (
    "Masalah",
    "Teori dan rancangan",
    "Metode",
    "Eksperimen dan hasil",
    "Analisis dan kesimpulan",
)

OUTLINE_TEMPLATE = """Using the PAPER TEXT, write an outline of exactly 5 paragraphs for a prose summary.
For each paragraph give a heading and 3-5 short key points (one line each).
Paragraphs: (1) Problem and motivation (2) Theory and design (3) Method (4) Experiments and results (5) Analysis, conclusion, limits.
Write the heading and every key point in Indonesian (keep technical terms, model names, dataset names, and metric names in English).
Every number you will need later must appear in a key point exactly as written in the PAPER TEXT.
Return JSON with exactly one key "paragraphs": each item has "heading" and "key_points" (list of strings).

PAPER TEXT:
{{PAPER_TEXT}}"""

PROSE_TEMPLATE = """Turn the OUTLINE into 5 paragraphs of flowing prose.
Rules: no bullet points; write every paragraph in Indonesian (keep technical terms, model names, dataset names, and metric names in English).
The "text" values MUST be in Indonesian even if the OUTLINE is written in English.
Set each paragraph "label" exactly by position: 1. Masalah 2. Teori dan rancangan 3. Metode 4. Eksperimen dan hasil 5. Analisis dan kesimpulan.
The application adds the bold lead-in automatically, so the "text" field must contain only the paragraph prose without any bold marker.
Include every number from the outline; do not add facts that are not in the outline.
Return JSON with exactly one key "paragraphs": each item has "label" and "text".
{SPLIT_HINT}
OUTLINE:
{{OUTLINE}}"""

OUTLINE_SCHEMA = schema_object(
    {
        "paragraphs": schema_array(
            schema_object(
                {"heading": {"type": "STRING"}, "key_points": schema_array({"type": "STRING"})},
                ["heading", "key_points"],
            )
        )
    },
    ["paragraphs"],
)
PROSE_SCHEMA = schema_object(
    {
        "paragraphs": schema_array(
            schema_object({"label": {"type": "STRING"}, "text": {"type": "STRING"}}, ["label", "text"])
        )
    },
    ["paragraphs"],
)
FORBIDDEN_LINE_RE = re.compile(r"^\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+)", re.MULTILINE)
LEADING_LABEL_RE = re.compile(r"^\s*\*\*(?P<label>[^*]+)\*\*\s*")
BLOCK_LABEL_RE = re.compile(r"\*\*(?P<label>[^*]+?)\*\*\s*")
LABEL_NUMBER_PREFIX_RE = re.compile(r"^\s*\d+[.)]\s*")


class ProseFormatGateError(ReportFormatError):
    """Error gate akhir ketika Format 01 melanggar struktur atau angka PAPER_TEXT."""


@dataclass(frozen=True)
class ProseParagraph:
    """Satu paragraf prosa final beserta label lead-in kanoniknya."""

    label: str
    text: str


def _require_mapping(payload: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(payload, Mapping):
        raise SchemaValidationError(f"{label} harus berupa object JSON")
    return payload


def normalize_label(value: str) -> str:
    """Menormalkan label paragraf menjadi teks kanonik tanpa nomor, bold, atau titik."""

    cleaned = LABEL_NUMBER_PREFIX_RE.sub("", value.strip().strip("*").strip())
    return cleaned.rstrip(".").strip()


def strip_leading_label(text: str, label: str) -> str:
    """Menghapus lead-in bold yang ditulis model di dalam field text."""

    match = LEADING_LABEL_RE.match(text)
    if match is None:
        return text
    if normalize_label(match.group("label")) != label:
        return text
    return text[match.end() :]


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SchemaValidationError(f"{label} harus string tidak kosong")
    return " ".join(value.split())


def validate_outline(payload: Any) -> dict[str, Any]:
    """Memvalidasi kerangka 5 paragraf beserta 3-5 poin kunci per paragraf."""

    source = _require_mapping(payload, "outline Format 01")
    paragraphs = source.get("paragraphs")
    if not isinstance(paragraphs, list) or len(paragraphs) != len(PARAGRAPH_LABELS):
        raise SchemaValidationError("outline Format 01 harus memuat tepat 5 paragraf")
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(paragraphs, start=1):
        entry = _require_mapping(item, f"outline paragraf {index}")
        heading = _require_text(entry.get("heading"), f"outline paragraf {index} heading")
        key_points = entry.get("key_points")
        if not isinstance(key_points, list) or not MIN_KEY_POINTS <= len(key_points) <= MAX_KEY_POINTS:
            raise SchemaValidationError(
                f"outline paragraf {index} harus memuat {MIN_KEY_POINTS}-{MAX_KEY_POINTS} key points"
            )
        points = [_require_text(point, f"outline paragraf {index} key point") for point in key_points]
        normalized.append({"heading": heading, "key_points": points})
    return {"paragraphs": normalized}


def _validate_prose_text(text: Any, label: str) -> str:
    if not isinstance(text, str) or not text.strip():
        raise SchemaValidationError(f"{label} harus string tidak kosong")
    if FORBIDDEN_LINE_RE.search(text):
        raise SchemaValidationError(f"{label} tidak boleh memuat heading atau butir")
    if "**" in text:
        raise SchemaValidationError(f"{label} tidak boleh memuat penanda bold")
    return " ".join(text.split())


def _normalize_prose_paragraph(entry: Any, index: int) -> dict[str, str]:
    item = _require_mapping(entry, f"prose paragraf {index}")
    label = normalize_label(_require_text(item.get("label"), f"prose paragraf {index} label"))
    if label != PARAGRAPH_LABELS[index - 1]:
        raise SchemaValidationError(f"prose paragraf {index} harus berlabel '{PARAGRAPH_LABELS[index - 1]}'")
    raw_text = item.get("text")
    cleaned = strip_leading_label(raw_text, label) if isinstance(raw_text, str) else raw_text
    return {"label": label, "text": _validate_prose_text(cleaned, f"prose paragraf {index}")}


def validate_prose(payload: Any) -> dict[str, Any]:
    """Memvalidasi 5 paragraf final beserta label kanonik sesuai urutan."""

    source = _require_mapping(payload, "prose Format 01")
    paragraphs = source.get("paragraphs")
    if not isinstance(paragraphs, list) or len(paragraphs) != len(PARAGRAPH_LABELS):
        raise SchemaValidationError("prose Format 01 harus memuat tepat 5 paragraf")
    return {"paragraphs": [_normalize_prose_paragraph(item, index) for index, item in enumerate(paragraphs, start=1)]}


def validate_prose_part(expected_labels: Sequence[str]) -> Any:
    """Membuat validator paragraf sebagian untuk mode pecah dua panggilan."""

    def validator(payload: Any) -> dict[str, Any]:
        source = _require_mapping(payload, "prose Format 01")
        paragraphs = source.get("paragraphs")
        if not isinstance(paragraphs, list) or len(paragraphs) != len(expected_labels):
            raise SchemaValidationError(f"prose Format 01 harus memuat tepat {len(expected_labels)} paragraf")
        normalized: list[dict[str, str]] = []
        for index, item in enumerate(paragraphs):
            entry = _require_mapping(item, f"prose paragraf {index + 1}")
            label = normalize_label(_require_text(entry.get("label"), f"prose paragraf {index + 1} label"))
            if label != expected_labels[index]:
                raise SchemaValidationError(f"prose paragraf {index + 1} harus berlabel '{expected_labels[index]}'")
            raw_text = entry.get("text")
            cleaned = strip_leading_label(raw_text, label) if isinstance(raw_text, str) else raw_text
            normalized.append({"label": label, "text": _validate_prose_text(cleaned, f"prose paragraf {index + 1}")})
        return {"paragraphs": normalized}

    return validator


def outline_prompt(paper_text: str) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 1 Format 01 (kerangka paragraf)."""

    user_content = OUTLINE_TEMPLATE.replace("{{PAPER_TEXT}}", paper_text.strip())
    return format_system_instruction(), user_content, OUTLINE_SCHEMA


def prose_prompt(
    outline: Mapping[str, Any], part: tuple[int, int] | None = None
) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 2 Format 01, dengan opsi pecah dua panggilan."""

    serialized = json.dumps({"paragraphs": outline.get("paragraphs", [])}, ensure_ascii=False, indent=2)
    split_hint = ""
    if part is not None:
        split_hint = f"Write only paragraphs {part[0]} to {part[1]}.\n"
    user_content = (
        PROSE_TEMPLATE.replace("{SPLIT_HINT}", split_hint).replace("{{OUTLINE}}", serialized)
    )
    return format_system_instruction(), user_content, PROSE_SCHEMA


def parse_prose_markdown(text: str) -> list[ProseParagraph]:
    """Memecah fixed_output V kembali menjadi daftar paragraf prosa."""

    matches = list(BLOCK_LABEL_RE.finditer(text))
    paragraphs: list[ProseParagraph] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = " ".join(text[start:end].split())
        if body:
            paragraphs.append(ProseParagraph(label=normalize_label(match.group("label")), text=body))
    if len(paragraphs) == len(PARAGRAPH_LABELS):
        return paragraphs
    fallback: list[ProseParagraph] = []
    for index, block in enumerate(block for block in text.split("\n\n") if block.strip()):
        if index >= len(PARAGRAPH_LABELS):
            break
        cleaned = " ".join(LEADING_LABEL_RE.sub("", block).split())
        if cleaned:
            fallback.append(ProseParagraph(label=PARAGRAPH_LABELS[index], text=cleaned))
    return fallback


def prose_findings(paragraphs: Sequence[ProseParagraph], paper_text: str) -> dict[str, Any]:
    """Mengumpulkan pelanggaran deterministik Format 01 pada paragraf final."""

    findings: list[dict[str, str]] = []
    if len(paragraphs) != len(PARAGRAPH_LABELS):
        findings.append(
            {"location": "paragraphs", "kind": "count", "detail": f"{len(paragraphs)} paragraf, harus 5"}
        )
    for index, paragraph in enumerate(paragraphs):
        if index >= len(PARAGRAPH_LABELS) or paragraph.label != PARAGRAPH_LABELS[index]:
            findings.append({"location": paragraph.label, "kind": "label", "detail": "label atau urutan salah"})
        if FORBIDDEN_LINE_RE.search(paragraph.text) or "**" in paragraph.text:
            findings.append({"location": paragraph.label, "kind": "structure", "detail": "memuat heading atau butir"})
        if not is_indonesian_text(paragraph.text):
            findings.append({"location": paragraph.label, "kind": "language", "detail": "paragraf dominan bahasa Inggris"})
    markdown = assemble_markdown(paragraphs)
    number_findings = [
        {"number": token, "detail": "angka tidak ada di PAPER TEXT"}
        for token in unsupported_numbers(markdown, paper_text)
    ]
    return {
        "version": FORMAT_VERSION,
        "passed": not findings and not number_findings,
        "findings": findings,
        "number_findings": number_findings,
    }


def assemble_markdown(paragraphs: Sequence[ProseParagraph]) -> str:
    """Menyusun Markdown final lima paragraf sesuai contoh Format 01."""

    blocks = [f"**{paragraph.label}.** {paragraph.text}" for paragraph in paragraphs]
    return "\n\n".join(blocks).rstrip() + "\n"
