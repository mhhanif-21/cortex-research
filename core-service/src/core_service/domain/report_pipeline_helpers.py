"""Helper presentasi bersama untuk adapter repositori pipeline laporan."""

from __future__ import annotations

from contracts.report_formats import paper_id_from_business_key, pipeline_version_from_business_key
from persistence.report_admission import REPORT_JOB_TYPES
from core_service.domain.report_pipeline_base import ReportPipelineNotFoundError


def report_job_identity(job):
    """Memvalidasi tipe job dan identitas paper serta format sebelum dibaca atau dimutasi."""
    try:
        if job["job_type"] not in REPORT_JOB_TYPES:
            raise ValueError("unsupported job type")
        return paper_id_from_business_key(job["business_key"]), pipeline_version_from_business_key(job["business_key"])
    except (TypeError, ValueError) as exc:
        raise ReportPipelineNotFoundError("report generation job not found") from exc


def report_title(markdown: str) -> str:
    """Extract the persisted report title without inventing presentation metadata."""

    for line in markdown.splitlines():
        candidate = line.strip()
        if candidate.startswith("# ") and candidate[2:].strip():
            return candidate[2:].strip()
    return "Untitled report"


def report_summary(markdown: str) -> str:
    """Menghasilkan cuplikan terbatas tanpa mengirim isi artefak lengkap ke daftar."""
    for line in markdown.splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            return text.removeprefix("- ").removeprefix("* ")[:240]
    return ""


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
        "SOURCE_CONTEXT_LIMIT",
        "REPORT_VISUAL_UNAVAILABLE",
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
