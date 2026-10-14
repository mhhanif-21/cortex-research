"""Transport HTTPS terbatas untuk layanan RSS resmi arXiv."""

from socket import timeout as SocketTimeout
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from compute_worker.domain.arxiv import ArxivMalformedDataError, ArxivTimeoutError, ArxivUpstreamError


_RSS_HOST = "rss.arxiv.org"


class _RSSRedirectHandler(HTTPRedirectHandler):
    """Menolak pengalihan RSS ke host atau skema yang tidak disetujui."""

    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        """Memvalidasi tujuan redirect sebelum urllib mengikutinya."""
        parsed = urlsplit(new_url)
        if parsed.scheme != "https" or parsed.hostname != _RSS_HOST:
            raise URLError("RSS redirect target is outside the approved host")
        return super().redirect_request(request, file_pointer, code, message, headers, new_url)


class ArxivRSSHTTPTransport:
    """Mengambil RSS dari host resmi dengan batas waktu, byte, dan redirect."""

    def __init__(self, *, timeout_seconds: float = 15.0, opener=None) -> None:
        """Mengikat opener HTTPS dan batas waktu untuk satu permintaan feed."""
        if timeout_seconds <= 0:
            raise ValueError("RSS timeout must be positive")
        self._timeout_seconds = timeout_seconds
        self._opener = opener or build_opener(_RSSRedirectHandler()).open
        self._rate_lock = threading.Lock()
        self._last_request_at: float | None = None

    def request_bytes(self, url: str, *, max_bytes: int) -> bytes:
        """Mengunduh satu feed berukuran terbatas dan memetakan kegagalan hulu."""
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https" or parsed.hostname != _RSS_HOST or parsed.username or parsed.password
            or parsed.port not in {None, 443}
        ):
            raise ArxivMalformedDataError("Arxiv RSS URL is outside the HTTPS allowlist")
        self._wait_for_rate_limit()
        request = Request(url, headers={
            "User-Agent": "cortex-research/0.1 (arXiv RSS client)",
            "Accept": "application/rss+xml, application/xml",
        }, method="GET")
        try:
            with self._opener(request, timeout=self._timeout_seconds) as response:
                status = getattr(response, "status", 200)
                if status == 429 or status >= 500:
                    raise ArxivUpstreamError("Arxiv RSS service is temporarily unavailable")
                if status != 200:
                    raise ArxivMalformedDataError("Arxiv RSS request was rejected")
                final_url = response.geturl() if hasattr(response, "geturl") else url
                final = urlsplit(final_url)
                if final.scheme != "https" or final.hostname != _RSS_HOST:
                    raise ArxivMalformedDataError("Arxiv RSS redirect left the approved host")
                payload = response.read(max_bytes + 1)
        except ArxivMalformedDataError:
            raise
        except HTTPError as exc:
            if exc.code >= 500 or exc.code == 429:
                raise ArxivUpstreamError("Arxiv RSS service is temporarily unavailable") from exc
            raise ArxivMalformedDataError("Arxiv RSS request was rejected") from exc
        except (TimeoutError, SocketTimeout) as exc:
            raise ArxivTimeoutError() from exc
        except URLError as exc:
            if "redirect" in str(exc.reason).lower() or "allowlist" in str(exc.reason).lower():
                raise ArxivMalformedDataError("Arxiv RSS redirect left the approved host") from exc
            raise ArxivUpstreamError("Arxiv RSS connection failed") from exc
        except OSError as exc:
            raise ArxivUpstreamError("Arxiv RSS connection failed") from exc
        if len(payload) > max_bytes:
            raise ArxivMalformedDataError("Arxiv RSS feed exceeds its approved size limit")
        return payload

    def _wait_for_rate_limit(self) -> None:
        """Menyerialkan feed kategori agar permintaan RSS berjeda minimal tiga detik."""
        with self._rate_lock:
            now = time.monotonic()
            if self._last_request_at is not None:
                delay = 3.0 - (now - self._last_request_at)
                if delay > 0:
                    time.sleep(delay)
            self._last_request_at = time.monotonic()
