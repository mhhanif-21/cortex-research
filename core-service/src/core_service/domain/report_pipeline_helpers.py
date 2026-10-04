"""Presentation helpers shared by the report pipeline repository adapters."""

from __future__ import annotations

import json


def report_title(markdown: str) -> str:
    """Extract the persisted report title without inventing presentation metadata."""

    for line in markdown.splitlines():
        candidate = line.strip()
        if candidate.startswith("# ") and candidate[2:].strip():
            return candidate[2:].strip()
    return "Untitled report"


def string_list(value: object) -> list[str]:
    """Coerce a JSON/array column into a clean list of non-empty strings."""

    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def public_job_status(status: str) -> str:
    """Map internal queue states onto the bounded public status vocabulary."""

    if status == "running":
        return "running"
    if status == "succeeded":
        return "succeeded"
    if status == "retryable":
        return "retryable"
    if status in {"failed", "cancelled"}:
        return "failed"
    return "queued"


def public_failure_code(value: object) -> str | None:
    """Redact an unknown failure reason to the stable public error vocabulary."""

    if not value:
        return None
    allowed = {
        "FULL_TEXT_HTML_UNAVAILABLE",
        "SOURCE_NORMALIZATION_FAILED",
        "SOURCE_REJECTED",
        "SOURCE_UNAVAILABLE",
        "PROVIDER_UNAVAILABLE",
        "PROVIDER_BUDGET_EXHAUSTED",
        "PROVIDER_TIMEOUT",
        "PROVIDER_AUTH",
        "PROVIDER_CREDENTIAL_UNAVAILABLE",
        "PROVIDER_APPROVAL_DENIED",
        "PROVIDER_REQUEST_INVALID",
        "PROVIDER_INPUT_TOO_LARGE",
        "MODEL_ROUTE_INVALID",
        "SCHEMA_INVALID",
        "VALIDATION_ERROR",
        "REPORT_QUALITY_FAILED",
        "PIPELINE_VERSION_INCOMPATIBLE",
        "UNKNOWN_FAILURE",
        "DEADLINE_EXCEEDED",
    }
    str_val = str(value)
    return str_val if str_val in allowed else "UNKNOWN_FAILURE"
