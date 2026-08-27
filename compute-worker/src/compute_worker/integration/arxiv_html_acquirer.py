"""Strict HTML-only full-text acquisition for the versioned report pipeline.

This boundary intentionally does not parse report structure and never requests a
PDF. It returns only validated Native arXiv or ar5iv HTML for a selected paper.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


SourceMode = Literal["native_arxiv_html", "ar5iv_html"]

_NATIVE_HOSTS = frozenset({"arxiv.org", "www.arxiv.org"})
_AR5IV_HOSTS = frozenset({"ar5iv.labs.arxiv.org"})
_HTML_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml"})
_IDENTIFIER_PATTERN = re.compile(
    r"^(?P<paper_id>(?:\d{4}\.\d{4,5}|[a-z][a-z.-]+(?:\.[a-z]{2})?/\d{7}))"
    r"(?P<revision>v[1-9]\d*)?$",
    re.IGNORECASE,
)
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


@dataclass(frozen=True)
class HtmlAcquisitionAttempt:
    """Safe diagnostic data for one Native/ar5iv acquisition attempt."""

    source_mode: SourceMode
    requested_url: str
    failure_kind: str
    http_status: int | None = None


@dataclass(frozen=True)
class AcquiredHtmlSource:
    """Validated full-text HTML ready for later normalization."""

    paper_identifier: str
    source_mode: SourceMode
    requested_url: str
    final_url: str
    html: str
    content_type: str
    content_hash: str
    fetched_at: datetime


class FullTextHtmlUnavailableError(RuntimeError):
    """Neither permitted HTML source produced a valid full-text paper."""

    code = "FULL_TEXT_HTML_UNAVAILABLE"
    llm_requests_used = 0

    def __init__(self, attempts: tuple[HtmlAcquisitionAttempt, ...]) -> None:
        self.attempts = attempts
        failure_summary = ", ".join(
            f"{attempt.source_mode}:{attempt.failure_kind}" for attempt in attempts
        )
        super().__init__(f"{self.code}: {failure_summary}")


class _SourceAcquisitionFailure(RuntimeError):
    """Internal failure that can be captured as one source-attempt outcome."""

    def __init__(
        self,
        failure_kind: str,
        *,
        http_status: int | None = None,
    ) -> None:
        self.failure_kind = failure_kind
        self.http_status = http_status
        super().__init__(failure_kind)


class _NoRedirectHandler(HTTPRedirectHandler):
    """Expose redirects to the acquirer so each target can be validated first."""

    def redirect_request(
        self,
        request: Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> None:
        del request, fp, code, msg, headers, newurl
        return None


class _FullTextEvidenceParser(HTMLParser):
    """Collect only minimal structural evidence; detailed parsing is Batch 3."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.has_html = False
        self.has_body = False
        self.has_article = False
        self.has_document_class = False
        self.heading_count = 0
        self.text_characters = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized_tag = tag.lower()
        if normalized_tag == "html":
            self.has_html = True
        elif normalized_tag == "body":
            self.has_body = True
        elif normalized_tag == "article":
            self.has_article = True
        elif normalized_tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading_count += 1

        attributes = {name.lower(): value or "" for name, value in attrs}
        classes = attributes.get("class", "").lower()
        if "ltx_document" in classes or "ltx_page_main" in classes:
            self.has_document_class = True

    def handle_data(self, data: str) -> None:
        self.text_characters += len(data.strip())


class ArxivFullTextHtmlAcquirer:
    """Acquire exactly one validated full-text HTML paper from trusted hosts."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 20.0,
        max_bytes: int = 8 * 1024 * 1024,
        max_redirects: int = 3,
        opener: Callable[..., object] | None = None,
        user_agent: str = "cortex-research/2.0 (+report-source-acquisition)",
    ) -> None:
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
        """Acquire native HTML first, then ar5iv, without any PDF branch."""

        normalized_identifier = self._normalize_identifier(paper_identifier)
        return await asyncio.to_thread(self._acquire_sync, normalized_identifier)

    def _acquire_sync(self, paper_identifier: str) -> AcquiredHtmlSource:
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
        value = self._header_value(headers, "Content-Type")
        content_type = value.split(";", maxsplit=1)[0].strip().lower()
        if content_type not in _HTML_CONTENT_TYPES:
            raise _SourceAcquisitionFailure("invalid_content_type")
        return content_type

    def _read_bounded(self, response: object) -> bytes:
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
        content_type = self._header_value(headers, "Content-Type")
        match = re.search(r"charset=([A-Za-z0-9._-]+)", content_type, flags=re.IGNORECASE)
        charset = match.group(1) if match else "utf-8"
        try:
            return payload.decode(charset)
        except (LookupError, UnicodeDecodeError) as exc:
            raise _SourceAcquisitionFailure("invalid_charset") from exc

    @staticmethod
    def _validate_full_text_html(html: str) -> None:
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
        return ArxivFullTextHtmlAcquirer._header_value(headers, "Location")

    @staticmethod
    def _header_value(headers: object | None, name: str) -> str:
        get = getattr(headers, "get", None)
        value = get(name, "") if callable(get) else ""
        return str(value or "").strip()

    @staticmethod
    def _normalize_identifier(paper_identifier: str) -> str:
        candidate = paper_identifier.strip()
        match = _IDENTIFIER_PATTERN.fullmatch(candidate)
        if match is None:
            raise ValueError("paper_identifier must be a validated arXiv identifier")
        return candidate

    @staticmethod
    def _source_url(source_mode: SourceMode, paper_identifier: str) -> str:
        host = "arxiv.org" if source_mode == "native_arxiv_html" else "ar5iv.labs.arxiv.org"
        encoded_identifier = quote(paper_identifier, safe="./")
        return f"https://{host}/html/{encoded_identifier}"


__all__ = [
    "AcquiredHtmlSource",
    "ArxivFullTextHtmlAcquirer",
    "FullTextHtmlUnavailableError",
    "HtmlAcquisitionAttempt",
    "SourceMode",
]
