"""Registry skema JSON dialek Gemini untuk seluruh stage format laporan."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from compute_worker.service.report_formats.critical_review import (
    ANSWERS_SCHEMA,
    CLAIMS_SCHEMA as REVIEW_CLAIMS_SCHEMA,
    SECTIONS_SCHEMA as REVIEW_SECTIONS_SCHEMA,
)
from compute_worker.service.report_formats.matrix import LINES_SCHEMA, NOTE_SCHEMA
from compute_worker.service.report_formats.number_facts import (
    ROWS_SCHEMA,
    RULES_SCHEMA,
    SECTIONS_SCHEMA as NUMBER_SECTIONS_SCHEMA,
)
from compute_worker.service.report_formats.prose import OUTLINE_SCHEMA, PROSE_SCHEMA
from compute_worker.service.report_formats.verification import VERIFICATION_SCHEMA

SCHEMA_PROSE_OUTLINE = "report-prose-outline@1.0"
SCHEMA_PROSE = "report-prose@1.0"
SCHEMA_ASPECT_LINES = "report-aspect-lines@1.0"
SCHEMA_MATRIX_NOTE = "report-matrix-note@1.0"
SCHEMA_NUMBER_RULES = "report-number-rules@1.0"
SCHEMA_NUMBER_ROWS = "report-number-rows@1.0"
SCHEMA_NUMBER_SECTIONS = "report-number-sections@1.0"
SCHEMA_REVIEW_CLAIMS = "report-review-claims@1.0"
SCHEMA_REVIEW_ANSWERS = "report-review-answers@1.0"
SCHEMA_REVIEW_SECTIONS = "report-review-sections@1.0"
SCHEMA_FORMAT_VERIFICATION = "report-format-verification@1.0"

STAGE_SCHEMA_IDS: dict[str, str] = {
    "format_outline": SCHEMA_PROSE_OUTLINE,
    "format_prose": SCHEMA_PROSE,
    "format_aspect_lines": SCHEMA_ASPECT_LINES,
    "format_note": SCHEMA_MATRIX_NOTE,
    "format_number_rules": SCHEMA_NUMBER_RULES,
    "format_number_rows": SCHEMA_NUMBER_ROWS,
    "format_number_sections": SCHEMA_NUMBER_SECTIONS,
    "format_review_claims": SCHEMA_REVIEW_CLAIMS,
    "format_review_answers": SCHEMA_REVIEW_ANSWERS,
    "format_review_sections": SCHEMA_REVIEW_SECTIONS,
    "format_verify": SCHEMA_FORMAT_VERIFICATION,
}

FORMAT_RAW_SCHEMAS: dict[str, dict[str, Any]] = {
    SCHEMA_PROSE_OUTLINE: OUTLINE_SCHEMA,
    SCHEMA_PROSE: PROSE_SCHEMA,
    SCHEMA_ASPECT_LINES: LINES_SCHEMA,
    SCHEMA_MATRIX_NOTE: NOTE_SCHEMA,
    SCHEMA_NUMBER_RULES: RULES_SCHEMA,
    SCHEMA_NUMBER_ROWS: ROWS_SCHEMA,
    SCHEMA_NUMBER_SECTIONS: NUMBER_SECTIONS_SCHEMA,
    SCHEMA_REVIEW_CLAIMS: REVIEW_CLAIMS_SCHEMA,
    SCHEMA_REVIEW_ANSWERS: ANSWERS_SCHEMA,
    SCHEMA_REVIEW_SECTIONS: REVIEW_SECTIONS_SCHEMA,
    SCHEMA_FORMAT_VERIFICATION: VERIFICATION_SCHEMA,
}


def response_schema_for_format(schema_id: str) -> dict[str, Any] | None:
    """Mengembalikan salinan skema mentah format atau None bila tidak terdaftar."""

    schema = FORMAT_RAW_SCHEMAS.get(schema_id)
    if schema is None:
        return None
    return deepcopy(schema)


def schema_id_for_stage(stage: str) -> str:
    """Mengembalikan id skema keluaran untuk satu stage format laporan."""

    try:
        return STAGE_SCHEMA_IDS[stage]
    except KeyError as exc:
        raise ValueError(f"unknown format stage: {stage}") from exc


__all__ = [
    "FORMAT_RAW_SCHEMAS",
    "SCHEMA_FORMAT_VERIFICATION",
    "STAGE_SCHEMA_IDS",
    "response_schema_for_format",
    "schema_id_for_stage",
]
