"""Tipe bersama dan helper validasi untuk kontrak pipeline laporan v2."""

from __future__ import annotations

import re
from typing import Literal


PipelineStage = Literal[
    "studio_chat",
    "studio_plan",
    "studio_write",
    "studio_evaluate",
    "daily_ranking",
    "inactivity_final_selection",
    "1a_content_plan",
    "1b_structure_plan",
    "3_write",
    "4_evaluate",
    "4b_repair",
    "5_signal",
    "format_outline",
    "format_prose",
    "format_aspect_lines",
    "format_note",
    "format_number_rows",
    "format_number_sections",
    "format_number_rules",
    "format_review_claims",
    "format_review_answers",
    "format_review_sections",
    "format_verify",
]
FailureKind = Literal[
    "timeout",
    "http_408",
    "http_429",
    "http_5xx",
    "invalid_json",
    "schema_invalid",
    "truncated_output",
    "credential_unavailable",
    "approval_denied",
    "input_too_large",
    "provider_http_error",
    "network_error",
    "cancelled",
    "budget_exhausted",
    "model_unavailable",
    "configuration_error",
]

FALLBACK_ELIGIBLE_FAILURE_KINDS: frozenset[str] = frozenset(
    {
        "timeout",
        "http_408",
        "http_429",
        "http_5xx",
        "invalid_json",
        "schema_invalid",
        "truncated_output",
    }
)

_STRUCTURAL_MARKER = re.compile(r"(?m)^\s*(?:#{1,6}\s|<!--|!\[|<\/?h[1-6][\s>])")
_ENGLISH_COMMON_WORDS = frozenset(
    {
        "the",
        "and",
        "that",
        "this",
        "with",
        "from",
        "for",
        "are",
        "was",
        "were",
        "method",
        "results",
        "paper",
        "study",
        "shows",
        "using",
        "into",
    }
)
_INDONESIAN_COMMON_WORDS = frozenset(
    {
        "dan",
        "yang",
        "untuk",
        "dengan",
        "pada",
        "dari",
        "ini",
        "dalam",
        "metode",
        "hasil",
        "penelitian",
        "menunjukkan",
        "sebagai",
        "oleh",
        "atau",
        "karena",
    }
)


def _require_non_blank(value: str) -> str:
    """Reject an empty or whitespace-only required string."""

    if not value.strip():
        raise ValueError("value must not be blank")
    return value


def _require_non_blank_or_none(value: str | None) -> str | None:
    """Apply the non-blank rule only when an optional value is present."""

    if value is None:
        return None
    return _require_non_blank(value)


def _validate_reference_values(values: list[str]) -> list[str]:
    """Ensure every reference value is non-blank without requiring a minimum count."""

    for value in values:
        _require_non_blank(value)
    return values


def _require_non_blank_references(values: list[str]) -> list[str]:
    """Require at least one reference and reject any blank entry."""

    if not values:
        raise ValueError("at least one reference is required")
    for value in values:
        _require_non_blank(value)
    return values


def _validate_body_text(value: str) -> str:
    """Reject structural markers and enforce Indonesian-dominant writer prose."""

    if _STRUCTURAL_MARKER.search(value):
        raise ValueError("writer prose cannot contain headings, HTML, or visual markers")
    words = re.findall(r"[A-Za-zÀ-ÿ]+", value.casefold())
    english = sum(word in _ENGLISH_COMMON_WORDS for word in words)
    indonesian = sum(word in _INDONESIAN_COMMON_WORDS for word in words)
    if english >= 3 and english > indonesian:
        raise ValueError("writer prose must be Indonesian-dominant")
    return value
