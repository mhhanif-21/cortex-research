"""Fasad akuisisi PDF ArXiv asli dan ekstraksi visual best-effort."""

from __future__ import annotations

from compute_worker.integration.arxiv_pdf_acquirer import (
    ArxivPdfAcquirer,
    _ARXIV_HOSTS,
    _NoRedirectHandler,
    _PDF_CONTENT_TYPES,
    _PDF_IDENTIFIER,
)
from compute_worker.integration.arxiv_pdf_figure_extractor import (
    PdfFigureExtractor,
    _CAPTION,
    _MIME_BY_FILTER,
    _caption_for_page,
    _resolve_pdf_object,
)
from compute_worker.integration.arxiv_pdf_visual_types import (
    AcquiredPdfSource,
    PdfFigureAsset,
    PdfVisualError,
    PdfVisualExtractionResult,
)


__all__ = [
    "AcquiredPdfSource",
    "ArxivPdfAcquirer",
    "PdfFigureAsset",
    "PdfFigureExtractor",
    "PdfVisualError",
    "PdfVisualExtractionResult",
]
