"""Bounded original-ArXiv-PDF acquisition and best-effort visual extraction."""

from __future__ import annotations

import asyncio
import hashlib
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pypdf import PdfReader


_ARXIV_HOSTS = frozenset({"arxiv.org", "www.arxiv.org"})
_PDF_CONTENT_TYPES = frozenset({"application/pdf", "application/x-pdf"})
_PDF_IDENTIFIER = re.compile(
    r"^(?P<paper_id>(?:\d{4}\.\d{4,5}|[a-z][a-z.-]+(?:\.[a-z]{2})?/\d{7}))"
    r"(?P<revision>v[1-9]\d*)$",
    re.IGNORECASE,
)
_CAPTION = re.compile(r"(?:figure|fig\.)\s*\d*\s*[:.\-]\s*(.+)", re.IGNORECASE)
_MIME_BY_FILTER = {
    "/DCTDecode": "image/jpeg",
    "/JPXDecode": "image/jp2",
}


class PdfVisualError(RuntimeError):
    """An original-PDF source cannot be safely acquired."""


@dataclass(frozen=True)
class AcquiredPdfSource:
    paper_identifier: str
    requested_url: str
    final_url: str
    content_type: str
    payload: bytes
    source_hash: str


@dataclass(frozen=True)
class PdfFigureAsset:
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
    status: Literal["complete", "partial", "empty", "failed"]
    figures: tuple[PdfFigureAsset, ...]
    findings: tuple[str, ...]


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        del request, fp, code, msg, headers, newurl
        return None


class ArxivPdfAcquirer:
    """Fetch one exact ArXiv PDF through a bounded allowlisted HTTPS request."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 20.0,
        max_bytes: int = 20 * 1024 * 1024,
        max_redirects: int = 3,
        opener: Callable[..., object] | None = None,
    ) -> None:
        if timeout_seconds <= 0 or max_bytes < 1024 or max_redirects < 0:
            raise ValueError("invalid PDF acquisition limits")
        self._timeout_seconds = timeout_seconds
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects
        self._opener = opener or build_opener(_NoRedirectHandler()).open

    async def acquire(self, paper_identifier: str) -> AcquiredPdfSource:
        identifier = self._normalize_identifier(paper_identifier)
        return await asyncio.to_thread(self._acquire_sync, identifier)

    def _acquire_sync(self, identifier: str) -> AcquiredPdfSource:
        requested_url = f"https://arxiv.org/pdf/{quote(identifier, safe='./')}.pdf"
        current_url = requested_url
        redirects = 0
        while True:
            self._validate_url(current_url, identifier)
            request = Request(
                current_url,
                headers={"Accept": "application/pdf", "User-Agent": "cortex-research/2.0"},
                method="GET",
            )
            try:
                response = self._opener(request, timeout=self._timeout_seconds)
                with response:
                    status = int(getattr(response, "status", 200) or 200)
                    if status in {301, 302, 303, 307, 308}:
                        current_url = self._next_redirect(
                            current_url,
                            self._header(getattr(response, "headers", None), "Location"),
                            identifier,
                            redirects,
                        )
                        redirects += 1
                        continue
                    if status != 200:
                        raise PdfVisualError("PDF request did not succeed")
                    final_url = str(getattr(response, "geturl", lambda: current_url)())
                    self._validate_url(final_url, identifier)
                    content_type = self._content_type(getattr(response, "headers", None))
                    payload = self._read_bounded(response, getattr(response, "headers", None))
                    if not payload.startswith(b"%PDF-"):
                        raise PdfVisualError("ArXiv response is not a PDF")
                    return AcquiredPdfSource(
                        paper_identifier=identifier,
                        requested_url=requested_url,
                        final_url=final_url,
                        content_type=content_type,
                        payload=payload,
                        source_hash=f"sha256:{hashlib.sha256(payload).hexdigest()}",
                    )
            except HTTPError as exc:
                if exc.code in {301, 302, 303, 307, 308}:
                    current_url = self._next_redirect(
                        current_url, self._header(exc.headers, "Location"), identifier, redirects
                    )
                    redirects += 1
                    continue
                raise PdfVisualError("PDF request did not succeed") from exc
            except (TimeoutError, socket.timeout, URLError, OSError) as exc:
                raise PdfVisualError("PDF source is temporarily unavailable") from exc

    def _next_redirect(self, current: str, location: str, identifier: str, redirects: int) -> str:
        if redirects >= self._max_redirects or not location:
            raise PdfVisualError("PDF redirect policy rejected the source")
        destination = urljoin(current, location)
        self._validate_url(destination, identifier)
        return destination

    @staticmethod
    def _normalize_identifier(value: str) -> str:
        candidate = value.strip()
        if _PDF_IDENTIFIER.fullmatch(candidate) is None:
            raise PdfVisualError("PDF acquisition requires an explicit ArXiv revision")
        return candidate

    @staticmethod
    def _validate_url(value: str, identifier: str) -> None:
        parsed = urlsplit(value)
        try:
            port = parsed.port
        except ValueError as exc:
            raise PdfVisualError("PDF URL is unsafe") from exc
        expected_paths = {f"/pdf/{identifier}", f"/pdf/{identifier}.pdf"}
        if (
            parsed.scheme != "https"
            or parsed.username is not None
            or parsed.password is not None
            or port not in (None, 443)
            or (parsed.hostname or "").casefold() not in _ARXIV_HOSTS
            or parsed.path.rstrip("/") not in expected_paths
        ):
            raise PdfVisualError("PDF URL is outside the ArXiv source allowlist")

    def _read_bounded(self, response: object, headers: object | None) -> bytes:
        length = self._header(headers, "Content-Length")
        if length:
            try:
                if int(length) > self._max_bytes:
                    raise PdfVisualError("PDF exceeds the configured size limit")
            except ValueError as exc:
                raise PdfVisualError("PDF content length is invalid") from exc
        read = getattr(response, "read", None)
        if not callable(read):
            raise PdfVisualError("PDF response is invalid")
        chunks: list[bytes] = []
        total = 0
        while total <= self._max_bytes:
            chunk = read(min(64 * 1024, self._max_bytes + 1 - total))
            if not chunk:
                break
            if not isinstance(chunk, bytes):
                raise PdfVisualError("PDF response is invalid")
            chunks.append(chunk)
            total += len(chunk)
            if total > self._max_bytes:
                raise PdfVisualError("PDF exceeds the configured size limit")
        if not chunks:
            raise PdfVisualError("PDF response is empty")
        return b"".join(chunks)

    @staticmethod
    def _content_type(headers: object | None) -> str:
        value = ArxivPdfAcquirer._header(headers, "Content-Type").split(";", 1)[0].strip().lower()
        if value not in _PDF_CONTENT_TYPES:
            raise PdfVisualError("PDF content type is not allowed")
        return value

    @staticmethod
    def _header(headers: object | None, name: str) -> str:
        get = getattr(headers, "get", None)
        return str(get(name, "") if callable(get) else "").strip()


class PdfFigureExtractor:
    """Extract embedded JPEG/JP2 figures while retaining PDF provenance in memory."""

    def __init__(
        self,
        *,
        max_asset_bytes: int = 4 * 1024 * 1024,
        reader_factory: Callable[[BytesIO], object] = PdfReader,
    ) -> None:
        if max_asset_bytes < 1024:
            raise ValueError("max_asset_bytes must be at least 1024")
        self._max_asset_bytes = max_asset_bytes
        self._reader_factory = reader_factory

    def extract(self, source: AcquiredPdfSource) -> PdfVisualExtractionResult:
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
            try:
                page_text = page.extract_text() or ""
                page_figures_before = len(figures)

                if PILImage is not None and hasattr(page, "images") and page.images:
                    for img in page.images:
                        try:
                            pil_img = img.image
                            if pil_img.width < 50 or pil_img.height < 50:
                                continue
                            if pil_img.mode in ("RGBA", "LA", "P"):
                                pil_img = pil_img.convert("RGB")
                            elif pil_img.mode not in ("RGB", "L"):
                                pil_img = pil_img.convert("RGB")
                            buf = BytesIO()
                            pil_img.save(buf, format="JPEG", quality=90)
                            payload = buf.getvalue()
                            if len(payload) > self._max_asset_bytes:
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
                        image = reference.get_object()
                        if str(image.get("/Subtype")) != "/Image":
                            continue
                        mime_type = _MIME_BY_FILTER.get(str(image.get("/Filter")))
                        if mime_type is None:
                            findings.append(f"page_{page_number}_unsupported_image_encoding")
                            continue
                        payload = image.get_data()
                        if not payload or len(payload) > self._max_asset_bytes:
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
    matches = _CAPTION.findall(page_text)
    if ordinal <= len(matches):
        caption = " ".join(matches[ordinal - 1].split())
        return caption or None
    return None


def _resolve_pdf_object(value: object) -> object:
    get_object = getattr(value, "get_object", None)
    return get_object() if callable(get_object) else value


__all__ = [
    "AcquiredPdfSource",
    "ArxivPdfAcquirer",
    "PdfFigureAsset",
    "PdfFigureExtractor",
    "PdfVisualError",
    "PdfVisualExtractionResult",
]
