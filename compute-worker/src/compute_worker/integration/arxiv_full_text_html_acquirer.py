"""Akuisisi HTML-only full-text yang ketat untuk pipeline laporan berversi."""

from __future__ import annotations

import asyncio
import hashlib
import re
import socket
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import Request, build_opener

from compute_worker.integration.arxiv_html_acquisition_types import (
    AcquiredHtmlSource,
    FullTextHtmlUnavailableError,
    HtmlAcquisitionAttempt,
    SourceMode,
    _AR5IV_HOSTS,
    _HTML_CONTENT_TYPES,
    _IDENTIFIER_PATTERN,
    _NATIVE_HOSTS,
    _REDIRECT_STATUSES,
    _SourceAcquisitionFailure,
)
from compute_worker.integration.arxiv_html_evidence import (
    _FullTextEvidenceParser,
    _NoRedirectHandler,
)


class ArxivFullTextHtmlAcquirer:
    """Mengambil tepat satu paper HTML full-text tervalidasi dari host tepercaya."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 20.0,
        max_bytes: int = 8 * 1024 * 1024,
        max_redirects: int = 3,
        opener: Callable[..., object] | None = None,
        user_agent: str = "cortex-research/2.0 (+report-source-acquisition)",
    ) -> None:
        """Mengikat timeout_seconds, max_bytes, max_redirects, opener, user_agent untuk operasi ArxivFullTextHtmlAcquirer."""
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_bytes < 1024:
            raise ValueError("max_bytes must be at least 1024")
        if max_redirects < 0:
            raise ValueError("max_redirects must not be negative")

        self._timeout_seconds = timeout_seconds
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects
        self._user_agent = user_agent
        self._opener = opener or build_opener(_NoRedirectHandler()).open

    async def acquire(self, paper_identifier: str) -> AcquiredHtmlSource:
        """Mengambil HTML native lebih dahulu, lalu ar5iv, tanpa cabang PDF."""

        normalized_identifier = self._normalize_identifier(paper_identifier)
        return await asyncio.to_thread(self._acquire_sync, normalized_identifier)

    def _acquire_sync(self, paper_identifier: str) -> AcquiredHtmlSource:
        """Mengambil sumber arXiv secara sinkron dengan batas ukuran, timeout dan redirect."""
        attempts: list[HtmlAcquisitionAttempt] = []
        for source_mode in ("native_arxiv_html", "ar5iv_html"):
            requested_url = self._source_url(source_mode, paper_identifier)
            try:
                return self._acquire_from_source(
                    source_mode=source_mode,
                    paper_identifier=paper_identifier,
                    requested_url=requested_url,
                )
            except _SourceAcquisitionFailure as exc:
                attempts.append(
                    HtmlAcquisitionAttempt(
                        source_mode=source_mode,
                        requested_url=requested_url,
                        failure_kind=exc.failure_kind,
                        http_status=exc.http_status,
                    )
                )

        raise FullTextHtmlUnavailableError(tuple(attempts))

    def _acquire_from_source(
        self,
        *,
        source_mode: SourceMode,
        paper_identifier: str,
        requested_url: str,
    ) -> AcquiredHtmlSource:
        """Mengambil HTML dari satu URL sumber arXiv dan memvalidasi responsnya."""
        current_url = requested_url
        redirects = 0

        while True:
            self._validate_url(
                current_url,
                source_mode=source_mode,
                paper_identifier=paper_identifier,
            )
            request = Request(
                current_url,
                headers={
                    "Accept": "text/html,application/xhtml+xml",
                    "User-Agent": self._user_agent,
                },
                method="GET",
            )
            try:
                response = self._opener(request, timeout=self._timeout_seconds)
                with response:
                    status = int(getattr(response, "status", 200) or 200)
                    if status in _REDIRECT_STATUSES:
                        location = self._location_from_headers(getattr(response, "headers", None))
                        current_url = self._next_redirect(
                            current_url,
                            location,
                            source_mode=source_mode,
                            paper_identifier=paper_identifier,
                            redirects=redirects,
                        )
                        redirects += 1
                        continue
                    if status != 200:
                        raise _SourceAcquisitionFailure("http_status", http_status=status)

                    geturl = getattr(response, "geturl", None)
                    if not callable(geturl):
                        raise _SourceAcquisitionFailure("invalid_response")
                    final_url = str(geturl())
                    self._validate_url(
                        final_url,
                        source_mode=source_mode,
                        paper_identifier=paper_identifier,
                    )
                    content_type = self._validated_content_type(getattr(response, "headers", None))
                    payload = self._read_bounded(response)
                    html = self._decode_html(payload, getattr(response, "headers", None))
                    self._validate_full_text_html(html)
                    return AcquiredHtmlSource(
                        paper_identifier=paper_identifier,
                        source_mode=source_mode,
                        requested_url=requested_url,
                        final_url=final_url,
                        html=html,
                        content_type=content_type,
                        content_hash=f"sha256:{hashlib.sha256(payload).hexdigest()}",
                        fetched_at=datetime.now(timezone.utc),
                    )
            except HTTPError as exc:
                if exc.code in _REDIRECT_STATUSES:
                    current_url = self._next_redirect(
                        current_url,
                        self._location_from_headers(exc.headers),
                        source_mode=source_mode,
                        paper_identifier=paper_identifier,
                        redirects=redirects,
                    )
                    redirects += 1
                    continue
                raise _SourceAcquisitionFailure("http_status", http_status=exc.code) from exc
            except _SourceAcquisitionFailure:
                raise
            except (TimeoutError, socket.timeout) as exc:
                raise _SourceAcquisitionFailure("timeout") from exc
            except URLError as exc:
                raise _SourceAcquisitionFailure("network_error") from exc
            except OSError as exc:
                raise _SourceAcquisitionFailure("network_error") from exc

    def _next_redirect(
        self,
        current_url: str,
        location: str,
        *,
        source_mode: SourceMode,
        paper_identifier: str,
        redirects: int,
    ) -> str:
        """Memvalidasi tujuan redirect berikutnya sebelum mengakses sumber arXiv."""
        if redirects >= self._max_redirects:
            raise _SourceAcquisitionFailure("redirect_limit_exceeded")
        if not location:
            raise _SourceAcquisitionFailure("redirect_missing_location")
        destination = urljoin(current_url, location)
        try:
            self._validate_url(
                destination,
                source_mode=source_mode,
                paper_identifier=paper_identifier,
            )
        except _SourceAcquisitionFailure as exc:
            raise _SourceAcquisitionFailure("unsafe_redirect") from exc
        return destination

    def _validate_url(
        self,
        url: str,
        *,
        source_mode: SourceMode,
        paper_identifier: str,
    ) -> None:
        """Menolak URL sumber di luar skema, host dan pola path arXiv yang diizinkan."""
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        allowed_hosts = _NATIVE_HOSTS if source_mode == "native_arxiv_html" else _AR5IV_HOSTS
        expected_path = f"/html/{paper_identifier}"
        try:
            port = parsed.port
        except ValueError as exc:
            raise _SourceAcquisitionFailure("unsafe_url") from exc
        if (
            parsed.scheme != "https"
            or parsed.username is not None
            or parsed.password is not None
            or port not in (None, 443)
            or host not in allowed_hosts
        ):
            raise _SourceAcquisitionFailure("unsafe_url")
        if parsed.path.rstrip("/") != expected_path:
            raise _SourceAcquisitionFailure("unexpected_paper_identity")

    def _validated_content_type(self, headers: object | None) -> str:
        """Memastikan tipe konten respons cocok untuk akuisisi HTML paper."""
        value = self._header_value(headers, "Content-Type")
        content_type = value.split(";", maxsplit=1)[0].strip().lower()
        if content_type not in _HTML_CONTENT_TYPES:
            raise _SourceAcquisitionFailure("invalid_content_type")
        return content_type

    def _read_bounded(self, response: object) -> bytes:
        """Membaca respons sumber sampai batas byte dan menolak payload berukuran berlebihan."""
        headers = getattr(response, "headers", None)
        content_length = self._header_value(headers, "Content-Length")
        if content_length:
            try:
                if int(content_length) > self._max_bytes:
                    raise _SourceAcquisitionFailure("response_too_large")
            except ValueError as exc:
                raise _SourceAcquisitionFailure("invalid_content_length") from exc

        read = getattr(response, "read", None)
        if not callable(read):
            raise _SourceAcquisitionFailure("invalid_response")
        chunks: list[bytes] = []
        total = 0
        while total <= self._max_bytes:
            chunk = read(min(64 * 1024, self._max_bytes + 1 - total))
            if not chunk:
                break
            if not isinstance(chunk, bytes):
                raise _SourceAcquisitionFailure("invalid_response")
            chunks.append(chunk)
            total += len(chunk)
            if total > self._max_bytes:
                raise _SourceAcquisitionFailure("response_too_large")
        if not chunks:
            raise _SourceAcquisitionFailure("empty_response")
        return b"".join(chunks)

    def _decode_html(self, payload: bytes, headers: object | None) -> str:
        """Mendekode byte HTML berdasarkan charset respons dengan penanganan kegagalan yang eksplisit."""
        content_type = self._header_value(headers, "Content-Type")
        match = re.search(r"charset=([A-Za-z0-9._-]+)", content_type, flags=re.IGNORECASE)
        charset = match.group(1) if match else "utf-8"
        try:
            return payload.decode(charset)
        except (LookupError, UnicodeDecodeError) as exc:
            raise _SourceAcquisitionFailure("invalid_charset") from exc

    @staticmethod
    def _validate_full_text_html(html: str) -> None:
        """Memastikan dokumen HTML berisi bukti teks lengkap paper yang diperlukan."""
        parser = _FullTextEvidenceParser()
        try:
            parser.feed(html)
            parser.close()
        except Exception as exc:
            raise _SourceAcquisitionFailure("invalid_html") from exc

        if not parser.has_html or not parser.has_body:
            raise _SourceAcquisitionFailure("not_html_document")
        if not parser.has_article and not parser.has_document_class:
            raise _SourceAcquisitionFailure("not_full_text_paper")
        if parser.heading_count < 1 or parser.text_characters < 512:
            raise _SourceAcquisitionFailure("not_full_text_paper")

    @staticmethod
    def _location_from_headers(headers: object | None) -> str:
        """Mengambil header lokasi redirect dari respons akuisisi HTML."""
        return ArxivFullTextHtmlAcquirer._header_value(headers, "Location")

    @staticmethod
    def _header_value(headers: object | None, name: str) -> str:
        """Membaca nilai header respons tanpa bergantung pada kapitalisasi namanya."""
        get = getattr(headers, "get", None)
        value = get(name, "") if callable(get) else ""
        return str(value or "").strip()

    @staticmethod
    def _normalize_identifier(paper_identifier: str) -> str:
        """Menormalisasi referensi arXiv ke identitas paper dan revisi yang didukung."""
        candidate = paper_identifier.strip()
        match = _IDENTIFIER_PATTERN.fullmatch(candidate)
        if match is None:
            raise ValueError("paper_identifier must be a validated arXiv identifier")
        return candidate

    @staticmethod
    def _source_url(source_mode: SourceMode, paper_identifier: str) -> str:
        """Membangun URL sumber resmi arXiv dari identitas paper yang sudah tervalidasi."""
        host = "arxiv.org" if source_mode == "native_arxiv_html" else "ar5iv.labs.arxiv.org"
        encoded_identifier = quote(paper_identifier, safe="./")
        return f"https://{host}/html/{encoded_identifier}"
