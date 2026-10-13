"""Mixin eksekusi pencarian dan parsing Atom untuk adapter Arxiv live."""

from __future__ import annotations

import re
import socket
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request

from compute_worker.domain.arxiv import (
    ArxivMalformedDataError,
    ArxivRateLimitError,
    ArxivTimeoutError,
    ArxivUpstreamError,
    RawCandidate,
    SearchInput,
    SearchOutput,
)
from compute_worker.integration.arxiv_adapter_support import (
    ATOM_NAMESPACE,
    MAX_RESULTS,
    _ARXIV_ID_PATTERN,
    _is_allowlisted_https_url,
)


class ArxivSearchMixin:
    """Mengeksekusi pencarian dan mem-parsing feed Atom Arxiv."""

    def _search_sync(self, request: SearchInput) -> SearchOutput:
        """Melakukan I/O pemblokiran yang dapat diulang di thread worker."""

        # Backend Lucene arXiv mengembalikan HTTP 406 saat operator boolean (AND, OR)
        # atau klausa tanggal dikombinasikan dengan sortBy=submittedDate.
        # Jika arxiv_category ditentukan atau dapat diekstraksi, gunakan query kategori bersih.
        search_query = request.query
        if request.arxiv_category:
            search_query = f"cat:{request.arxiv_category}"
        elif "submittedDate" in search_query or " AND " in search_query:
            m = re.search(r"cat:([a-zA-Z\-]+(?:\.[a-zA-Z\-]+)?)", search_query)
            if m:
                search_query = f"cat:{m.group(1)}"

        params = urlencode(
            {
                "search_query": search_query,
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
            if not self._custom_opener:
                try:
                    import httpx
                    resp = httpx.get(
                        request_url,
                        headers={"User-Agent": self._user_agent, "Accept": "*/*"},
                        timeout=self._timeout_seconds,
                        follow_redirects=True,
                    )
                    status = resp.status_code
                    if status == 429:
                        last_error = ArxivRateLimitError()
                    elif status in {408, 504}:
                        last_error = ArxivTimeoutError()
                    elif status >= 500:
                        last_error = ArxivUpstreamError(f"Arxiv API returned HTTP {status}")
                    elif status != 200:
                        raise ArxivMalformedDataError(f"Arxiv API rejected the request with HTTP {status}")
                    else:
                        return self._parse_feed(resp.content, request.query_hash)
                except ArxivMalformedDataError:
                    raise
                except (ArxivRateLimitError, ArxivTimeoutError, ArxivUpstreamError) as exc:
                    last_error = exc
                except (httpx.TimeoutException, socket.timeout) as exc:
                    last_error = ArxivTimeoutError()
                    last_error.__cause__ = exc
                except Exception as exc:
                    last_error = ArxivUpstreamError(f"Arxiv API connection failed: {exc}")
                    last_error.__cause__ = exc
            else:
                try:
                    http_request = Request(
                        request_url,
                        headers={
                            "User-Agent": self._user_agent,
                            "Accept": "*/*",
                            "Accept-Encoding": "gzip, deflate",
                        },
                        method="GET",
                    )
                    with self._opener(http_request, timeout=self._timeout_seconds) as response:
                        status = getattr(response, "status", 200)
                        if status != 200:
                            raise ArxivUpstreamError(f"Arxiv API returned HTTP {status}")
                        payload = response.read()
                        if hasattr(response, "headers") and response.headers.get("Content-Encoding") in ("gzip", "deflate"):
                            import gzip
                            try:
                                payload = gzip.decompress(payload)
                            except Exception:
                                pass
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

        if last_error is None:
            # Penjaga defensif: retry hanya berakhir lewat exception yang tercatat.
            raise ArxivUpstreamError("Arxiv API retry loop exited without a captured error")
        raise last_error

    def _parse_feed(self, payload: bytes, query_hash: str) -> SearchOutput:
        """Mem-parsing entri Atom dan menolak metadata wajib yang cacat."""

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
        """Memetakan satu entri Atom ke kontrak kandidat bertipe."""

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
        """Membaca anak Atom wajib atau memunculkan error parse terminal."""

        child = parent.find(f"{{{ATOM_NAMESPACE}}}{local_name}")
        value = " ".join((child.text or "").split()) if child is not None else ""
        if not value:
            raise ArxivMalformedDataError(f"Arxiv entry is missing {local_name}")
        return value

    @staticmethod
    def _parse_datetime(value: str) -> datetime:
        """Mem-parsing stempel waktu ISO/RFC dan menormalkannya ke UTC aware."""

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
