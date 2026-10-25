"""Fasad akuisisi HTML-only full-text untuk pipeline laporan berversi."""

from __future__ import annotations

from compute_worker.integration.arxiv_full_text_html_acquirer import (
    ArxivFullTextHtmlAcquirer,
)
from compute_worker.integration.arxiv_html_acquisition_types import (
    AcquiredHtmlSource,
    FullTextHtmlUnavailableError,
    HtmlAcquisitionAttempt,
    SourceMode,
)


__all__ = [
    "AcquiredHtmlSource",
    "ArxivFullTextHtmlAcquirer",
    "FullTextHtmlUnavailableError",
    "HtmlAcquisitionAttempt",
    "SourceMode",
]
