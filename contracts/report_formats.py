"""Registry identitas lima format laporan yang didukung jalur produksi."""

from __future__ import annotations

from typing import Final
from uuid import UUID

PIPELINE_VERSION_SOURCE_READTHROUGH = "html_single_paper_v2"
PIPELINE_VERSION_PROSE_SUMMARY = "prose_summary_v1"
PIPELINE_VERSION_ASPECT_MATRIX = "aspect_matrix_v1"
PIPELINE_VERSION_NUMBER_FACTS = "number_facts_v1"
PIPELINE_VERSION_CRITICAL_REVIEW = "critical_review_v1"
CUSTOM_FORMAT_PIPELINE = "custom_format_v1"

SOURCE_READTHROUGH: Final[str] = PIPELINE_VERSION_SOURCE_READTHROUGH

SUPPORTED_PIPELINE_VERSIONS: Final[tuple[str, ...]] = (
    PIPELINE_VERSION_SOURCE_READTHROUGH,
    PIPELINE_VERSION_PROSE_SUMMARY,
    PIPELINE_VERSION_ASPECT_MATRIX,
    PIPELINE_VERSION_NUMBER_FACTS,
    PIPELINE_VERSION_CRITICAL_REVIEW,
)

ADDITIONAL_PIPELINE_VERSIONS: Final[tuple[str, ...]] = SUPPORTED_PIPELINE_VERSIONS[1:]
READABLE_PIPELINE_VERSIONS: Final[tuple[str, ...]] = SUPPORTED_PIPELINE_VERSIONS + (CUSTOM_FORMAT_PIPELINE,)

REPORT_FORMAT_LABELS: Final[dict[str, str]] = {
    PIPELINE_VERSION_SOURCE_READTHROUGH: "Source Readthrough",
    PIPELINE_VERSION_PROSE_SUMMARY: "Prose Summary",
    PIPELINE_VERSION_ASPECT_MATRIX: "Aspect Matrix",
    PIPELINE_VERSION_NUMBER_FACTS: "Number Facts",
    PIPELINE_VERSION_CRITICAL_REVIEW: "Critical Review",
}

REPORT_FORMAT_GRAPH_VERSIONS: Final[dict[str, str]] = {
    PIPELINE_VERSION_SOURCE_READTHROUGH: "html-single-paper-graph-v2",
    PIPELINE_VERSION_PROSE_SUMMARY: "prose-summary-graph-v1",
    PIPELINE_VERSION_ASPECT_MATRIX: "aspect-matrix-graph-v1",
    PIPELINE_VERSION_NUMBER_FACTS: "number-facts-graph-v1",
    PIPELINE_VERSION_CRITICAL_REVIEW: "critical-review-graph-v1",
}


def is_supported_pipeline_version(pipeline_version: str) -> bool:
    """Menilai apakah sebuah versi pipeline report termasuk format didukung."""

    return pipeline_version in SUPPORTED_PIPELINE_VERSIONS


def format_label(pipeline_version: str) -> str:
    """Mengembalikan label bahasa Inggris untuk satu versi pipeline report."""

    if pipeline_version == CUSTOM_FORMAT_PIPELINE:
        return "Custom Format"
    try:
        return REPORT_FORMAT_LABELS[pipeline_version]
    except KeyError as exc:
        raise ValueError(f"unknown report pipeline version: {pipeline_version}") from exc


def pipeline_version_from_business_key(value: str | None) -> str:
    """Mengekstrak versi pipeline report dari business key job queue."""

    if value and value.startswith("custom:"):
        parts = value.split(":")
        if len(parts) != 3:
            raise ValueError("custom report key must contain format and paper IDs")
        UUID(parts[1])
        UUID(parts[2])
        return CUSTOM_FORMAT_PIPELINE
    if not value or not value.startswith("report:"):
        raise ValueError("report job tidak memiliki business key versi pipeline")
    parts = value.split(":")
    if len(parts) != 3 or not parts[1] or not parts[2]:
        raise ValueError("business key report tidak berformat report:<version>:<paper>")
    pipeline_version = parts[1]
    if not is_supported_pipeline_version(pipeline_version):
        raise ValueError(f"versi pipeline report tidak didukung: {pipeline_version}")
    return pipeline_version


def paper_id_from_business_key(value: str | None) -> UUID:
    """Mengekstrak paper id dari business key report dengan versi tervalidasi."""

    pipeline_version_from_business_key(value)
    try:
        return UUID(str(value).rsplit(":", 1)[-1])
    except (TypeError, ValueError) as exc:
        raise ValueError("business key report memuat paper identifier tidak valid") from exc


__all__ = [
    "ADDITIONAL_PIPELINE_VERSIONS",
    "PIPELINE_VERSION_ASPECT_MATRIX",
    "PIPELINE_VERSION_CRITICAL_REVIEW",
    "PIPELINE_VERSION_NUMBER_FACTS",
    "PIPELINE_VERSION_PROSE_SUMMARY",
    "PIPELINE_VERSION_SOURCE_READTHROUGH",
    "REPORT_FORMAT_GRAPH_VERSIONS",
    "REPORT_FORMAT_LABELS",
    "SOURCE_READTHROUGH",
    "SUPPORTED_PIPELINE_VERSIONS",
    "format_label",
    "is_supported_pipeline_version",
    "paper_id_from_business_key",
    "pipeline_version_from_business_key",
]
