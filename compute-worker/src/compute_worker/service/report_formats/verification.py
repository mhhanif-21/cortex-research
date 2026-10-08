"""Verifikasi V generik dan pemeriksaan angka untuk seluruh format keluaran.

Modul ini menyediakan template, validator, dan helper angka bersama sehingga
setiap format cukup menyiapkan parser fixed_output dan gate strukturnya sendiri.
"""

from __future__ import annotations

from typing import Any, Mapping

from compute_worker.service.report_formats.errors import ReportFormatError
from compute_worker.service.report_formats.number_check import unsupported_numbers
from compute_worker.service.report_formats.paper_text import format_system_instruction
from compute_worker.service.report_formats.schema import schema_array, schema_object

VERIFICATION_TEMPLATE = """Check the OUTPUT against the PAPER TEXT.
Step 1: List every number, name, or claim in OUTPUT that does NOT appear in PAPER TEXT.
        Write "NONE" if everything appears.
Step 2: Rewrite OUTPUT with those items corrected or removed. Keep the format identical. {FORMAT_HINT}
The "fixed_output" MUST be the COMPLETE rewritten output with every paragraph, table, row, and section.
Never summarize, shorten, or drop any part of OUTPUT.

Return JSON with exactly two keys:
"issues": list of strings (write ["NONE"] when everything appears),
"fixed_output": the full rewritten output keeping the exact same format.

PAPER TEXT:
{{PAPER_TEXT}}

OUTPUT:
{{OUTPUT}}"""
VERIFICATION_SCHEMA = schema_object(
    {"issues": schema_array({"type": "STRING"}), "fixed_output": {"type": "STRING"}},
    ["issues", "fixed_output"],
)


def validate_verification(payload: Any) -> dict[str, Any]:
    """Memvalidasi keluaran verifikasi V: daftar issues dan fixed_output penuh."""

    if not isinstance(payload, Mapping):
        raise ReportFormatError("verifikasi V harus berupa object JSON")
    issues = payload.get("issues")
    fixed_output = payload.get("fixed_output")
    if not isinstance(issues, list) or any(not isinstance(item, str) for item in issues):
        raise ReportFormatError("verifikasi V.issues harus array string")
    if not isinstance(fixed_output, str) or not fixed_output.strip():
        raise ReportFormatError("verifikasi V.fixed_output harus string tidak kosong")
    return {"issues": [item.strip() for item in issues], "fixed_output": fixed_output.strip()}


def verification_prompt(
    *,
    source_text: str,
    output_markdown: str,
    format_hint: str,
) -> tuple[str, str, dict[str, Any]]:
    """Membangun request verifikasi V generik terhadap PAPER TEXT."""

    user_content = (
        VERIFICATION_TEMPLATE.replace("{FORMAT_HINT}", format_hint.strip())
        .replace("{{PAPER_TEXT}}", source_text.strip())
        .replace("{{OUTPUT}}", output_markdown.strip())
    )
    return format_system_instruction(), user_content, VERIFICATION_SCHEMA


def issues_are_clean(issues: Any) -> bool:
    """Menilai apakah verifikasi V melaporkan tidak ada koreksi sama sekali."""

    return all(str(issue).strip().upper() == "NONE" for issue in issues)


__all__ = [
    "VERIFICATION_SCHEMA",
    "issues_are_clean",
    "unsupported_numbers",
    "validate_verification",
    "verification_prompt",
]
