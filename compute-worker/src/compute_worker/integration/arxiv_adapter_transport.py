"""Mixin transport HTTP terbatas dan validasi untuk adapter Arxiv live."""

from __future__ import annotations

import re
import socket
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.request import Request

from compute_worker.domain.arxiv import (
    ArxivFetchInput,
    ArxivMalformedDataError,
    ArxivRateLimitError,
    ArxivTimeoutError,
    ArxivUpstreamError,
    SearchInput,
)
from compute_worker.integration.arxiv_adapter_support import (
    MAX_RESULTS,
    _ARXIV_ID_ONLY_PATTERN,
    _is_allowlisted_https_url,
)


class ArxivTransportMixin:
    """Menyediakan permintaan HTTPS terbatas dan validasi permintaan."""

    def _validate_fetch_request(self, request: ArxivFetchInput) -> None:
        """Menolak referensi sumber yang cacat sebelum panggilan provider apa pun."""

        if not _ARXIV_ID_ONLY_PATTERN.fullmatch(request.arxiv_id):
            raise ArxivMalformedDataError("Arxiv ID has an invalid format")
        if request.revision is not None and not re.fullmatch(r"v\d+", request.revision):
            raise ArxivMalformedDataError("Arxiv revision has an invalid format")

    def _request_bytes(self, url: str, *, accept: str, max_bytes: int) -> bytes:
        """Melakukan satu HTTPS GET terbatas dan dapat diulang di dalam allowlist."""

        if not _is_allowlisted_https_url(url):
            raise ArxivMalformedDataError("Arxiv source URL must use the HTTPS allowlist")

        last_error: ArxivMalformedDataError | ArxivRateLimitError | ArxivTimeoutError | ArxivUpstreamError | None = None
        for attempt in range(self._max_retries + 1):
            self._wait_for_rate_limit()
            try:
                http_request = Request(
                    url,
                    headers={"User-Agent": self._user_agent, "Accept": accept},
                    method="GET",
                )
                with self._opener(http_request, timeout=self._timeout_seconds) as response:
                    status = getattr(response, "status", 200)
                    if status == 429:
                        raise ArxivRateLimitError()
                    if status in {408, 504}:
                        raise ArxivTimeoutError()
                    if status >= 500:
                        raise ArxivUpstreamError(f"Arxiv source returned HTTP {status}")
                    if status != 200:
                        raise ArxivMalformedDataError(f"Arxiv source returned HTTP {status}")
                    final_url = response.geturl() if hasattr(response, "geturl") else url
                    if not _is_allowlisted_https_url(final_url):
                        raise ArxivMalformedDataError("Arxiv redirect left the HTTPS allowlist")
                    return self._read_bounded(response, max_bytes)
            except ArxivMalformedDataError:
                raise
            except (ArxivRateLimitError, ArxivTimeoutError, ArxivUpstreamError) as exc:
                last_error = exc
            except HTTPError as exc:
                if exc.code == 429:
                    last_error = ArxivRateLimitError()
                elif exc.code in {408, 504}:
                    last_error = ArxivTimeoutError()
                elif exc.code >= 500:
                    last_error = ArxivUpstreamError(f"Arxiv source returned HTTP {exc.code}")
                else:
                    raise ArxivMalformedDataError(
                        f"Arxiv source rejected the request with HTTP {exc.code}"
                    ) from exc
            except (TimeoutError, socket.timeout) as exc:
                last_error = ArxivTimeoutError()
                last_error.__cause__ = exc
            except URLError as exc:
                reason = str(exc.reason).lower()
                if "allowlist" in reason or "redirect" in reason and "https" in reason:
                    raise ArxivMalformedDataError("Arxiv redirect left the HTTPS allowlist") from exc
                last_error = ArxivTimeoutError() if "timeout" in reason else ArxivUpstreamError(
                    "Arxiv source connection failed"
                )
                last_error.__cause__ = exc

            if attempt < self._max_retries:
                delay = (0.5 * (2**attempt)) + self._jitter(0.0, 0.25)
                self._sleep(delay)

        if last_error is None:
            # Penjaga defensif: retry hanya berakhir lewat exception yang tercatat.
            raise ArxivUpstreamError("Arxiv source retry loop exited without a captured error")
        raise last_error

    @staticmethod
    def _read_bounded(response, max_bytes: int) -> bytes:
        """Membaca paling banyak batas byte yang disetujui dan menolak sumber besar."""

        chunks: list[bytes] = []
        total = 0
        while total <= max_bytes:
            chunk = response.read(min(64 * 1024, max_bytes + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > max_bytes:
                raise ArxivMalformedDataError("Arxiv source exceeds the approved size limit")
        return b"".join(chunks)

    def _extract_text(self, pdf_payload: bytes) -> str:
        """Mengekstrak teks terbatas dari PDF kanonik tanpa menerima keluaran kosong."""

        try:
            from pypdf import PdfReader

            reader = PdfReader(BytesIO(pdf_payload), strict=False)
            if reader.is_encrypted:
                raise ArxivMalformedDataError("Arxiv PDF is encrypted and cannot be read")
            pages: list[str] = []
            for page in reader.pages:
                page_text = page.extract_text() or ""
                if page_text.strip():
                    pages.append(page_text.strip())
            full_text = "\n\n".join(pages).strip()
        except ArxivMalformedDataError:
            raise
        except Exception as exc:
            raise ArxivMalformedDataError("Arxiv PDF text extraction failed") from exc

        if not full_text:
            raise ArxivMalformedDataError("Arxiv PDF text extraction produced no text")
        if len(full_text) > self._max_text_characters:
            raise ArxivMalformedDataError("Arxiv extracted text exceeds the approved size limit")
        return full_text

    def _validate_request(self, request: SearchInput) -> None:
        """Menolak metadata kebijakan yang tidak lengkap sebelum operasi jaringan."""

        if not request.query.strip() or not request.arxiv_category.strip():
            raise ArxivMalformedDataError("validated Arxiv query and category are required")
        if request.page < 1 or not 1 <= request.limit <= MAX_RESULTS:
            raise ArxivMalformedDataError("Arxiv page and limit are outside the approved bounds")
        if request.date_from is None or request.date_to is None:
            raise ArxivMalformedDataError("validated Arxiv date window is required")
        if request.date_from >= request.date_to:
            raise ArxivMalformedDataError("Arxiv date window is invalid")

    def _wait_for_rate_limit(self) -> None:
        """Menyerialkan permintaan per instans adapter dengan jeda terbatas."""

        with self._rate_lock:
            now = self._clock()
            if self._last_request_at is not None:
                remaining = self._min_request_interval_seconds - (now - self._last_request_at)
                if remaining > 0:
                    self._sleep(remaining)
            self._last_request_at = self._clock()
