"""Live Arxiv REST/XML adapter for the S5A-T03 acceptance boundary.

The adapter is Arxiv-only, uses an allowlisted HTTPS endpoint, performs
bounded GET retries, and converts only validated Atom entries into typed
domain candidates. It never fabricates a candidate when required metadata is
missing. Deterministic tests inject the opener, clock, sleeper, and jitter;
the owner path uses the real opener through Docker.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from random import uniform
import re
import socket
import threading
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)
import xml.etree.ElementTree as ET

from compute_worker.domain.arxiv import (
    ArxivMalformedDataError,
    ArxivPort,
    ArxivRateLimitError,
    ArxivTimeoutError,
    ArxivUpstreamError,
    ArxivFetchInput,
    RawCandidate,
    SearchInput,
    SearchOutput,
    SourceArtifact,
)


DEFAULT_ARXIV_API_URL = "https://export.arxiv.org/api/query"
ALLOWED_ARXIV_HOSTS = frozenset({"arxiv.org", "export.arxiv.org"})
DEFAULT_USER_AGENT = "cortex-research/0.1 (Arxiv API client)"
MAX_RESULTS = 10
ATOM_NAMESPACE = "http://www.w3.org/2005/Atom"
ARXIV_NAMESPACE = "http://arxiv.org/schemas/atom"
_ARXIV_ID_PATTERN = re.compile(r"(?P<id>\d{4}\.\d{4,5})(?P<revision>v\d+)$")


def _is_allowlisted_https_url(value: str) -> bool:
    """Return whether a URL satisfies the IC-ARXIV HTTPS/domain boundary."""

    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return (
        parsed.scheme.lower() == "https"
        and (parsed.hostname or "").lower() in ALLOWED_ARXIV_HOSTS
    )


class _AllowlistedRedirectHandler(HTTPRedirectHandler):
    """Reject redirects outside the approved Arxiv HTTPS boundary."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_allowlisted_https_url(newurl):
            raise URLError("redirect target is outside the Arxiv HTTPS allowlist")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _default_opener():
    """Create the production opener with an Arxiv-only redirect policy."""

    return build_opener(_AllowlistedRedirectHandler()).open


class ArxivLiveAdapter(ArxivPort):
    """Fetch and parse real Arxiv search results through the typed port.

    Args:
        api_url: HTTPS Arxiv API endpoint; host must be allowlisted.
        user_agent: Identifying user-agent sent to Arxiv.
        timeout_seconds: Per-request network timeout.
        max_retries: Number of bounded retries after the initial attempt.
        min_request_interval_seconds: Per-adapter rate-limit spacing.
        opener: Injectable ``urlopen``-compatible function for tests.
        sleeper: Injectable blocking sleep function for deterministic tests.
        clock: Injectable monotonic clock used by the rate guard.
        jitter: Injectable bounded jitter function for retry tests.

    Raises:
        ValueError: If the endpoint is not HTTPS or leaves the Arxiv allowlist.
        Arxiv*Error: For typed timeout, rate-limit, upstream, or malformed data.
    """

    def __init__(
        self,
        *,
        api_url: str = DEFAULT_ARXIV_API_URL,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_seconds: float = 10.0,
        max_retries: int = 1,
        min_request_interval_seconds: float = 3.0,
        opener: Callable | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        jitter: Callable[[float, float], float] = uniform,
    ) -> None:
        if not _is_allowlisted_https_url(api_url):
            raise ValueError("Arxiv API URL must use an allowlisted HTTPS host")
        if timeout_seconds <= 0 or max_retries < 0 or min_request_interval_seconds < 0:
            raise ValueError("timeout, retries, and rate interval must be non-negative bounds")
        if not user_agent.strip():
            raise ValueError("user_agent is required")

        self._api_url = api_url
        self._user_agent = user_agent
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._min_request_interval_seconds = min_request_interval_seconds
        self._opener = opener or _default_opener()
        self._sleep = sleeper
        self._clock = clock
        self._jitter = jitter
        self._rate_lock = threading.Lock()
        self._last_request_at: float | None = None

    async def search_arxiv(self, request: SearchInput) -> SearchOutput:
        """Execute one bounded Arxiv search without blocking the event loop."""

        self._validate_request(request)
        return await asyncio.to_thread(self._search_sync, request)

    async def fetch_arxiv(self, request: ArxivFetchInput) -> SourceArtifact:
        """Reject asset fetch explicitly until the later T06 acquisition task.

        The shared ``ArxivPort`` includes search and fetch. T03 owns only the
        search/10-candidate boundary; silently pretending to fetch an asset
        would violate AID-008's no-fabrication rule, so the unsupported path is
        terminal and typed until T06 supplies the real implementation.
        """

        raise ArxivMalformedDataError("Arxiv asset fetch is deferred to S5A-T06")

    def _validate_request(self, request: SearchInput) -> None:
        """Reject incomplete policy metadata before any network operation."""

        if not request.query.strip() or not request.arxiv_category.strip():
            raise ArxivMalformedDataError("validated Arxiv query and category are required")
        if request.page < 1 or not 1 <= request.limit <= MAX_RESULTS:
            raise ArxivMalformedDataError("Arxiv page and limit are outside the approved bounds")
        if request.date_from is None or request.date_to is None:
            raise ArxivMalformedDataError("validated Arxiv date window is required")
        if request.date_from >= request.date_to:
            raise ArxivMalformedDataError("Arxiv date window is invalid")

    def _wait_for_rate_limit(self) -> None:
        """Serialize requests per adapter instance with a bounded cooldown."""

        with self._rate_lock:
            now = self._clock()
            if self._last_request_at is not None:
                remaining = self._min_request_interval_seconds - (now - self._last_request_at)
                if remaining > 0:
                    self._sleep(remaining)
            self._last_request_at = self._clock()

    def _search_sync(self, request: SearchInput) -> SearchOutput:
        """Perform retryable blocking I/O in the worker thread."""

        params = urlencode(
            {
                "search_query": request.query,
                "start": (request.page - 1) * request.limit,
                "max_results": request.limit,
                "sortBy": request.sort_by,
                "sortOrder": request.sort_order,
            }
        )
        request_url = f"{self._api_url}?{params}"
        last_error = None

        for attempt in range(self._max_retries + 1):
            self._wait_for_rate_limit()
            try:
                http_request = Request(
                    request_url,
                    headers={"User-Agent": self._user_agent, "Accept": "application/atom+xml"},
                    method="GET",
                )
                with self._opener(http_request, timeout=self._timeout_seconds) as response:
                    status = getattr(response, "status", 200)
                    if status != 200:
                        raise ArxivUpstreamError(f"Arxiv API returned HTTP {status}")
                    payload = response.read()
                return self._parse_feed(payload, request.query_hash)
            except HTTPError as exc:
                if exc.code == 429:
                    last_error = ArxivRateLimitError()
                elif exc.code >= 500:
                    last_error = ArxivUpstreamError(f"Arxiv API returned HTTP {exc.code}")
                elif exc.code in {408, 504}:
                    last_error = ArxivTimeoutError()
                else:
                    raise ArxivMalformedDataError(f"Arxiv API rejected the request with HTTP {exc.code}") from exc
            except (TimeoutError, socket.timeout) as exc:
                last_error = ArxivTimeoutError()
                last_error.__cause__ = exc
            except URLError as exc:
                reason = str(exc.reason).lower()
                if "timed out" in reason or "timeout" in reason:
                    last_error = ArxivTimeoutError()
                else:
                    last_error = ArxivUpstreamError("Arxiv API connection failed")
                last_error.__cause__ = exc

            if attempt < self._max_retries:
                delay = (0.5 * (2**attempt)) + self._jitter(0.0, 0.25)
                self._sleep(delay)

        assert last_error is not None
        raise last_error

    def _parse_feed(self, payload: bytes, query_hash: str) -> SearchOutput:
        """Parse Atom entries and reject malformed required metadata."""

        try:
            root = ET.fromstring(payload)
        except ET.ParseError as exc:
            raise ArxivMalformedDataError("Arxiv response was not valid XML") from exc

        candidates: list[RawCandidate] = []
        seen: set[tuple[str, str]] = set()
        entries = root.findall(f"{{{ATOM_NAMESPACE}}}entry")
        for entry in entries:
            candidate = self._parse_entry(entry, len(candidates) + 1)
            identity = (candidate.arxiv_id, candidate.revision)
            if identity in seen:
                continue
            seen.add(identity)
            candidates.append(candidate)

        return SearchOutput(
            candidates=candidates[:MAX_RESULTS],
            query_hash=query_hash,
            fetched_at=datetime.now(timezone.utc),
        )

    def _parse_entry(self, entry: ET.Element, search_rank: int) -> RawCandidate:
        """Map one Atom entry to the typed candidate contract."""

        entry_id = self._required_text(entry, "id")
        match = _ARXIV_ID_PATTERN.search(entry_id.rstrip("/"))
        if match is None:
            raise ArxivMalformedDataError("Arxiv entry has an invalid revision identity")
        arxiv_id = match.group("id")
        revision = match.group("revision")

        title = " ".join(self._required_text(entry, "title").split())
        abstract = " ".join(self._required_text(entry, "summary").split())
        published_at = self._parse_datetime(self._required_text(entry, "published"))
        updated_at = self._parse_datetime(self._required_text(entry, "updated"))
        authors = [
            self._required_text(author, "name")
            for author in entry.findall(f"{{{ATOM_NAMESPACE}}}author")
        ]
        if not authors:
            raise ArxivMalformedDataError("Arxiv entry has no authors")

        categories = [
            value
            for value in (
                category.attrib.get("term", "").strip()
                for category in entry.findall(f"{{{ATOM_NAMESPACE}}}category")
            )
            if value
        ]
        if not categories:
            raise ArxivMalformedDataError("Arxiv entry has no categories")

        pdf_url = None
        for link in entry.findall(f"{{{ATOM_NAMESPACE}}}link"):
            if link.attrib.get("title", "").lower() == "pdf" or link.attrib.get("type") == "application/pdf":
                pdf_url = link.attrib.get("href", "").strip()
                break
        if not pdf_url or not _is_allowlisted_https_url(pdf_url):
            raise ArxivMalformedDataError("Arxiv entry has no allowlisted PDF URL")

        source_url = f"https://arxiv.org/abs/{arxiv_id}{revision}"
        return RawCandidate(
            arxiv_id=arxiv_id,
            revision=revision,
            title=title,
            abstract=abstract,
            published_at=published_at,
            source_url=source_url,
            search_rank=search_rank,
            authors=authors,
            categories=categories,
            updated_at=updated_at,
            pdf_url=pdf_url,
        )

    @staticmethod
    def _required_text(parent: ET.Element, local_name: str) -> str:
        """Read a required Atom child or raise a terminal parse error."""

        child = parent.find(f"{{{ATOM_NAMESPACE}}}{local_name}")
        value = " ".join((child.text or "").split()) if child is not None else ""
        if not value:
            raise ArxivMalformedDataError(f"Arxiv entry is missing {local_name}")
        return value

    @staticmethod
    def _parse_datetime(value: str) -> datetime:
        """Parse an ISO/RFC timestamp and normalize it to aware UTC."""

        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(value)
            except (TypeError, ValueError) as exc:
                raise ArxivMalformedDataError("Arxiv entry has an invalid timestamp") from exc
        if parsed.tzinfo is None:
            raise ArxivMalformedDataError("Arxiv timestamp has no timezone")
        return parsed.astimezone(timezone.utc)
