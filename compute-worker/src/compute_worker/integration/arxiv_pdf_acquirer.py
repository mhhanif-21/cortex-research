"""Akuisisi PDF ArXiv asli secara terbatas dengan allowlist host HTTPS."""

from __future__ import annotations

import asyncio
import hashlib
import re
import socket
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from compute_worker.integration.arxiv_pdf_visual_types import (
    AcquiredPdfSource,
    PdfVisualError,
)


_ARXIV_HOSTS = frozenset({"arxiv.org", "www.arxiv.org"})
_PDF_CONTENT_TYPES = frozenset({"application/pdf", "application/x-pdf"})
_PDF_IDENTIFIER = re.compile(
    r"^(?P<paper_id>(?:\d{4}\.\d{4,5}|[a-z][a-z.-]+(?:\.[a-z]{2})?/\d{7}))"
    r"(?P<revision>v[1-9]\d*)$",
    re.IGNORECASE,
)


class _NoRedirectHandler(HTTPRedirectHandler):
    """Menolak seluruh pengalihan agar setiap target divalidasi lebih dahulu."""

    def redirect_request(self, request, fp, code, msg, headers, newurl):
        """Menerapkan kebijakan redirect HTTP pada boundary akuisisi sumber arXiv."""
        del request, fp, code, msg, headers, newurl
        return None


class ArxivPdfAcquirer:
    """Mengambil satu PDF ArXiv persis melalui permintaan HTTPS terbatas."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 20.0,
        max_bytes: int = 20 * 1024 * 1024,
        max_redirects: int = 3,
        opener: Callable[..., object] | None = None,
    ) -> None:
        """Mengikat timeout_seconds, max_bytes, max_redirects, opener untuk operasi ArxivPdfAcquirer."""
        if timeout_seconds <= 0 or max_bytes < 1024 or max_redirects < 0:
            raise ValueError("invalid PDF acquisition limits")
        self._timeout_seconds = timeout_seconds
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects
        self._opener = opener or build_opener(_NoRedirectHandler()).open

    async def acquire(self, paper_identifier: str) -> AcquiredPdfSource:
        """Mengunduh sumber PDF arxiv untuk identifikasi paper yang diberikan."""
        identifier = self._normalize_identifier(paper_identifier)
        return await asyncio.to_thread(self._acquire_sync, identifier)

    def _acquire_sync(self, identifier: str) -> AcquiredPdfSource:
        """Mengambil sumber arXiv secara sinkron dengan batas ukuran, timeout dan redirect."""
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
        """Memvalidasi tujuan redirect berikutnya sebelum mengakses sumber arXiv."""
        if redirects >= self._max_redirects or not location:
            raise PdfVisualError("PDF redirect policy rejected the source")
        destination = urljoin(current, location)
        self._validate_url(destination, identifier)
        return destination

    @staticmethod
    def _normalize_identifier(value: str) -> str:
        """Menormalisasi referensi arXiv ke identitas paper dan revisi yang didukung."""
        candidate = value.strip()
        if _PDF_IDENTIFIER.fullmatch(candidate) is None:
            raise PdfVisualError("PDF acquisition requires an explicit ArXiv revision")
        return candidate

    @staticmethod
    def _validate_url(value: str, identifier: str) -> None:
        """Menolak URL sumber di luar skema, host dan pola path arXiv yang diizinkan."""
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
        """Membaca respons sumber sampai batas byte dan menolak payload berukuran berlebihan."""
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
        """Membaca dan menormalisasi tipe konten pada respons PDF arXiv."""
        value = ArxivPdfAcquirer._header(headers, "Content-Type").split(";", 1)[0].strip().lower()
        if value not in _PDF_CONTENT_TYPES:
            raise PdfVisualError("PDF content type is not allowed")
        return value

    @staticmethod
    def _header(headers: object | None, name: str) -> str:
        """Membaca satu header respons HTTP dengan pencocokan nama tanpa peka kapitalisasi."""
        get = getattr(headers, "get", None)
        return str(get(name, "") if callable(get) else "").strip()
