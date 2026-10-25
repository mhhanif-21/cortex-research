"""Ekstraksi gambar tertanam dari PDF asli secara best-effort di memori."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from io import BytesIO

from pypdf import PdfReader
from compute_worker.integration.controlled_image_fetch import MAX_IMAGE_PIXELS, decode_image

from compute_worker.integration.arxiv_pdf_visual_types import (
    AcquiredPdfSource,
    PdfFigureAsset,
    PdfVisualExtractionResult,
)


_CAPTION = re.compile(r"(?:figure|fig\.)\s*\d*\s*[:.\-]\s*(.+)", re.IGNORECASE)
_MIME_BY_FILTER = {
    "/DCTDecode": "image/jpeg",
    "/JPXDecode": "image/jp2",
}


class PdfFigureExtractor:
    """Mengekstrak gambar JPEG/JP2 tertanam sambil mempertahankan provenans PDF."""

    def __init__(
        self,
        *,
        max_asset_bytes: int = 4 * 1024 * 1024,
        reader_factory: Callable[[BytesIO], object] = PdfReader,
    ) -> None:
        """Mengikat max_asset_bytes, reader_factory untuk operasi PdfFigureExtractor."""
        if max_asset_bytes < 1024:
            raise ValueError("max_asset_bytes must be at least 1024")
        self._max_asset_bytes = max_asset_bytes
        self._reader_factory = reader_factory

    def extract(self, source: AcquiredPdfSource) -> PdfVisualExtractionResult:
        """Mengekstrak hasil visual dari sumber PDF yang telah diunduh."""
        try:
            reader = self._reader_factory(BytesIO(source.payload), strict=True)
        except Exception:
            return PdfVisualExtractionResult("failed", (), ("original_pdf_unreadable",))

        figures: list[PdfFigureAsset] = []
        findings: list[str] = []

        try:
            from PIL import Image as PILImage
        except ImportError:
            PILImage = None

        for page_number, page in enumerate(reader.pages, start=1):
            if page_number > 100 or len(figures) >= 24 or sum(len(item.payload) for item in figures) >= 16 * 1024 * 1024:
                findings.append("pdf_visual_budget_exhausted")
                break
            try:
                page_text = page.extract_text() or ""
                page_figures_before = len(figures)

                if PILImage is not None and hasattr(page, "images") and page.images:
                    for img in page.images:
                        if len(figures) >= 24 or sum(len(item.payload) for item in figures) >= 16 * 1024 * 1024:
                            break
                        try:
                            pil_img = img.image
                            if pil_img.width * pil_img.height > MAX_IMAGE_PIXELS:
                                findings.append(f"page_{page_number}_unsafe_image_dimensions")
                                continue
                            if pil_img.width < 50 or pil_img.height < 50:
                                continue
                            if pil_img.mode in ("RGBA", "LA", "P"):
                                pil_img = pil_img.convert("RGB")
                            elif pil_img.mode not in ("RGB", "L"):
                                pil_img = pil_img.convert("RGB")
                            buf = BytesIO()
                            pil_img.save(buf, format="JPEG", quality=90)
                            payload = buf.getvalue()
                            if len(payload) > self._max_asset_bytes or sum(len(item.payload) for item in figures) + len(payload) > 16 * 1024 * 1024:
                                findings.append(f"page_{page_number}_unsafe_image_size")
                                continue
                            ordinal = len(figures) + 1
                            caption = _caption_for_page(page_text, ordinal)
                            figures.append(
                                PdfFigureAsset(
                                    figure_id=f"pdf-figure-{ordinal}",
                                    ordinal=ordinal,
                                    page_number=page_number,
                                    caption=caption,
                                    caption_hash=(
                                        f"sha256:{hashlib.sha256(caption.encode()).hexdigest()}"
                                        if caption else None
                                    ),
                                    source_hash=source.source_hash,
                                    asset_hash=f"sha256:{hashlib.sha256(payload).hexdigest()}",
                                    mime_type="image/jpeg",
                                    width=pil_img.width,
                                    height=pil_img.height,
                                    payload=payload,
                                )
                            )
                        except Exception:
                            findings.append(f"page_{page_number}_image_conversion_failed")

                if len(figures) == page_figures_before:
                    resources = _resolve_pdf_object(page.get("/Resources")) or {}
                    xobjects = _resolve_pdf_object(resources.get("/XObject")) or {}
                    for _, reference in xobjects.items():
                        if len(figures) >= 24 or sum(len(item.payload) for item in figures) >= 16 * 1024 * 1024:
                            break
                        image = reference.get_object()
                        if str(image.get("/Subtype")) != "/Image":
                            continue
                        if not 0 < int(image.get("/Width", 0)) * int(image.get("/Height", 0)) <= MAX_IMAGE_PIXELS:
                            findings.append(f"page_{page_number}_unsafe_image_dimensions")
                            continue
                        mime_type = _MIME_BY_FILTER.get(str(image.get("/Filter")))
                        if mime_type is None:
                            findings.append(f"page_{page_number}_unsupported_image_encoding")
                            continue
                        payload = image.get_data()
                        if not payload or len(payload) > self._max_asset_bytes or sum(len(item.payload) for item in figures) + len(payload) > 16 * 1024 * 1024:
                            findings.append(f"page_{page_number}_unsafe_image_size")
                            continue
                        if mime_type == "image/jpeg":
                            try:
                                payload = decode_image(payload, mime_type, max_bytes=self._max_asset_bytes)
                            except (OSError, ValueError):
                                findings.append(f"page_{page_number}_invalid_image_payload")
                                continue
                        ordinal = len(figures) + 1
                        caption = _caption_for_page(page_text, ordinal)
                        figures.append(
                            PdfFigureAsset(
                                figure_id=f"pdf-figure-{ordinal}",
                                ordinal=ordinal,
                                page_number=page_number,
                                caption=caption,
                                caption_hash=(
                                    f"sha256:{hashlib.sha256(caption.encode()).hexdigest()}"
                                    if caption else None
                                ),
                                source_hash=source.source_hash,
                                asset_hash=f"sha256:{hashlib.sha256(payload).hexdigest()}",
                                mime_type=mime_type,
                                width=int(image.get("/Width", 0)),
                                height=int(image.get("/Height", 0)),
                                payload=payload,
                            )
                        )
            except Exception:
                findings.append(f"page_{page_number}_extraction_failed")

        if figures:
            return PdfVisualExtractionResult(
                "partial" if findings else "complete", tuple(figures), tuple(findings)
            )
        return PdfVisualExtractionResult(
            "partial" if findings else "empty", (), tuple(findings)
        )


def _caption_for_page(page_text: str, ordinal: int) -> str | None:
    """Mengambil teks caption gambar sesuai urutan ordinal pada satu halaman."""

    matches = _CAPTION.findall(page_text)
    if ordinal <= len(matches):
        caption = " ".join(matches[ordinal - 1].split())
        return caption or None
    return None


def _resolve_pdf_object(value: object) -> object:
    """Menyelesaikan objek PDF tidak langsung menjadi objek konkretnya."""

    get_object = getattr(value, "get_object", None)
    return get_object() if callable(get_object) else value
