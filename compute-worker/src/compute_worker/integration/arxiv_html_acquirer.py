"""Fasad akuisisi HTML-only full-text untuk pipeline laporan berversi.

Batas ini sengaja tidak mem-parsing struktur laporan dan tidak pernah meminta PDF.
Fasad hanya mengembalikan HTML Native arXiv atau ar5iv tervalidasi untuk paper terpilih.
"""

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
