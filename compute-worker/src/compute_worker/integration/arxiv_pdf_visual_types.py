"""Tipe kontrak bersama untuk akuisisi dan ekstraksi visual PDF ArXiv asli."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


class PdfVisualError(RuntimeError):
    """Sumber PDF asli tidak dapat diambil dengan aman."""


@dataclass(frozen=True)
class AcquiredPdfSource:
    """Payload PDF tervalidasi beserta metadata asal-usul sumber."""

    paper_identifier: str
    requested_url: str
    final_url: str
    content_type: str
    payload: bytes
    source_hash: str


@dataclass(frozen=True)
class PdfFigureAsset:
    """Satu aset gambar yang diekstrak dari PDF asli beserta provenansnya."""

    figure_id: str
    ordinal: int
    page_number: int
    caption: str | None
    caption_hash: str | None
    source_hash: str
    asset_hash: str
    mime_type: str
    width: int
    height: int
    payload: bytes


@dataclass(frozen=True)
class PdfVisualExtractionResult:
    """Hasil ekstraksi visual PDF beserta temuan non-fatal."""

    status: Literal["complete", "partial", "empty", "failed"]
    figures: tuple[PdfFigureAsset, ...]
    findings: tuple[str, ...]
