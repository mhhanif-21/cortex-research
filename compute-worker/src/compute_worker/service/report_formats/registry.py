"""Registry generator format laporan produksi per versi pipeline."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from contracts.report_formats import (
    PIPELINE_VERSION_ASPECT_MATRIX,
    PIPELINE_VERSION_CRITICAL_REVIEW,
    PIPELINE_VERSION_NUMBER_FACTS,
    PIPELINE_VERSION_PROSE_SUMMARY,
)
from compute_worker.service.report_formats.critical_review_service import (
    generate_critical_review,
)
from compute_worker.service.report_formats.errors import ReportFormatError
from compute_worker.service.report_formats.matrix_service import generate_matrix
from compute_worker.service.report_formats.number_facts_service import generate_number_facts
from compute_worker.service.report_formats.prose_service import generate_prose

FormatGenerator = Callable[..., Awaitable[Any]]

FORMAT_GENERATORS: dict[str, FormatGenerator] = {
    PIPELINE_VERSION_PROSE_SUMMARY: generate_prose,
    PIPELINE_VERSION_ASPECT_MATRIX: generate_matrix,
    PIPELINE_VERSION_NUMBER_FACTS: generate_number_facts,
    PIPELINE_VERSION_CRITICAL_REVIEW: generate_critical_review,
}


def get_format_generator(pipeline_version: str) -> FormatGenerator:
    """Mengembalikan generator format untuk satu versi pipeline yang didukung."""

    try:
        return FORMAT_GENERATORS[pipeline_version]
    except KeyError as exc:
        raise ReportFormatError(
            f"tidak ada generator format untuk pipeline_version '{pipeline_version}'"
        ) from exc


__all__ = [
    "FORMAT_GENERATORS",
    "FormatGenerator",
    "get_format_generator",
]
