"""Model domain arXiv terpadu, konstanta, dan adapter metadata Atom live."""

from __future__ import annotations

import asyncio
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime

from contracts.arxiv_catalog import (
    ALLOWED_CATEGORIES, ARXIV_TAXONOMY, CATEGORY_ALIASES, SYSTEM_CATEGORIES,
    ArxivCategoryGroup, ArxivSubcategory, resolve_catalog_entry, resolve_catalog_key,
)

_ID = re.compile(r"^([0-9]{4}\.[0-9]{4,5})(?:v([1-9][0-9]*))?$")
_URL = re.compile(r"^https://arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5})(?:v([1-9][0-9]*))?(?:\.pdf)?$")
_ATOM = "{http://www.w3.org/2005/Atom}"


class ManualArxivError(ValueError):
    """Base error for manual or on-demand arXiv operations."""


class ArxivNotFoundError(ManualArxivError):
    """Raised when the requested arXiv paper or revision cannot be found."""


class WithdrawnConfirmationRequired(ManualArxivError):
    """Raised when attempting to generate a report for a withdrawn paper without confirmation."""


@dataclass(frozen=True)
class ArxivReference:
    """Parsed arXiv identifier and optional revision."""
    identifier: str
    revision: str | None


@dataclass(frozen=True)
class ArxivMetadata:
    """Canonical metadata extracted from the official arXiv Atom feed."""
    identifier: str
    revision: str
    title: str
    abstract_en: str
    authors: list[str]
    published_at: datetime
    withdrawn: bool



def parse_arxiv_reference(value: str) -> ArxivReference:
    """Mengurai hanya ID modern atau URL resmi arXiv dengan format yang didukung."""
    if not isinstance(value, str):
        raise ManualArxivError("arxiv_input must be an Arxiv ID or https://arxiv.org URL")
    normalized = value.strip()
    if any(character.isspace() for character in normalized):
        raise ManualArxivError("Arxiv reference must not contain embedded whitespace")
    match = _ID.fullmatch(normalized)
    if match is None:
        try:
            parsed = urllib.parse.urlsplit(normalized)
        except ValueError as exc:
            raise ManualArxivError("invalid Arxiv URL") from exc
        if parsed.scheme != "https" or parsed.netloc != "arxiv.org":
            raise ManualArxivError("arxiv_input must be an Arxiv ID or https://arxiv.org URL")
        if parsed.query not in {"", "download=true"} or parsed.fragment not in {"", "abstract"}:
            raise ManualArxivError("unsupported Arxiv URL query or fragment")
        path = parsed.path.removesuffix("/")
        if path.startswith("/abs/") and path.endswith(".pdf"):
            raise ManualArxivError("PDF suffix requires the Arxiv PDF route")
        match = _URL.fullmatch(f"https://arxiv.org{path}")
    if match is None or (match.group(2) is not None and int(match.group(2)) < 1):
        raise ManualArxivError("arxiv_input must be an Arxiv ID or https://arxiv.org URL")
    identifier = match.group(1)
    if not 1 <= int(identifier[2:4]) <= 12:
        raise ManualArxivError("Arxiv identifier month must be valid")
    return ArxivReference(identifier, f"v{match.group(2)}" if match.group(2) else None)


class ArxivLiveMetadataAdapter:
    """Official HTTPS Atom lookup; no synthetic metadata is available at runtime."""

    async def resolve(self, reference: ArxivReference) -> ArxivMetadata:
        """Meresolusi referensi arxiv menjadi metadata live dari arxiv API."""
        query = urllib.parse.urlencode({"id_list": reference.identifier + (reference.revision or "")})
        url = f"https://export.arxiv.org/api/query?{query}"
        try:
            payload = await asyncio.to_thread(self._fetch, url)
        except (OSError, TimeoutError) as exc:
            raise ManualArxivError("Arxiv metadata is temporarily unavailable") from exc
        try:
            root = ET.fromstring(payload)
        except ET.ParseError as exc:
            raise ManualArxivError("Arxiv returned invalid metadata") from exc
        entry = root.find(f"{_ATOM}entry")
        if entry is None:
            raise ArxivNotFoundError("Arxiv paper not found")
        identifier = (entry.findtext(f"{_ATOM}id") or "").rstrip("/").rsplit("/", 1)[-1]
        parsed = _ID.fullmatch(identifier)
        if parsed is None:
            raise ManualArxivError("Arxiv returned an invalid identifier")
        revision = f"v{parsed.group(2) or '1'}"
        if reference.revision and revision != reference.revision:
            raise ArxivNotFoundError("requested Arxiv revision was not found")
        title = " ".join((entry.findtext(f"{_ATOM}title") or "").split())
        abstract = " ".join((entry.findtext(f"{_ATOM}summary") or "").split())
        try:
            published = datetime.fromisoformat(
                (entry.findtext(f"{_ATOM}published") or "").replace("Z", "+00:00")
            )
        except ValueError as exc:
            raise ManualArxivError("Arxiv metadata has an invalid publication time") from exc
        if not title or not abstract:
            raise ManualArxivError("Arxiv metadata is incomplete")
        authors = [" ".join((a.findtext(f"{_ATOM}name") or "").split()) for a in entry.findall(f"{_ATOM}author")]
        withdrawn = "withdrawn" in abstract.casefold() or "withdrawn" in title.casefold()
        return ArxivMetadata(parsed.group(1), revision, title, abstract, [a for a in authors if a], published, withdrawn)

    @staticmethod
    def _fetch(url: str) -> bytes:
        """Mengambil metadata arXiv melalui client HTTP pada event loop aktif."""
        for attempt in range(2):
            try:
                try:
                    import httpx
                    resp = httpx.get(
                        url,
                        headers={"User-Agent": "cortex-research/2.0", "Accept": "*/*"},
                        timeout=30.0,
                        follow_redirects=True,
                    )
                    resp.raise_for_status()
                    return resp.content
                except ImportError:
                    pass
                req = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": "cortex-research/2.0",
                        "Accept": "*/*",
                        "Accept-Encoding": "gzip, deflate",
                    },
                )
                with urllib.request.urlopen(req, timeout=30) as response:
                    payload = response.read(1_000_000)
                    if hasattr(response, "headers") and response.headers.get("Content-Encoding") in ("gzip", "deflate"):
                        import gzip
                        try:
                            payload = gzip.decompress(payload)
                        except Exception:
                            pass
                    return payload
            except (OSError, TimeoutError, Exception):
                if attempt == 0:
                    time.sleep(2)
                    continue
                raise

    async def search_by_category(self, category: str, max_results: int = 30) -> list[ArxivMetadata]:
        """Mencari metadata arxiv terbaru berdasarkan kategori tertentu."""
        query = urllib.parse.urlencode({
            "search_query": f"cat:{category}",
            "sortBy": "submittedDate",
            "sortOrder": "descending",
            "max_results": max_results,
        })
        url = f"https://export.arxiv.org/api/query?{query}"
        try:
            payload = await asyncio.to_thread(self._fetch, url)
        except (OSError, TimeoutError) as exc:
            raise ManualArxivError("Arxiv metadata is temporarily unavailable") from exc
        try:
            root = ET.fromstring(payload)
        except ET.ParseError as exc:
            raise ManualArxivError("Arxiv returned invalid metadata") from exc

        results = []
        for entry in root.findall(f"{_ATOM}entry"):
            identifier = (entry.findtext(f"{_ATOM}id") or "").rstrip("/").rsplit("/", 1)[-1]
            parsed = _ID.fullmatch(identifier)
            if parsed is None:
                continue
            revision = f"v{parsed.group(2) or '1'}"
            title = " ".join((entry.findtext(f"{_ATOM}title") or "").split())
            abstract = " ".join((entry.findtext(f"{_ATOM}summary") or "").split())
            try:
                published = datetime.fromisoformat(
                    (entry.findtext(f"{_ATOM}published") or "").replace("Z", "+00:00")
                )
            except ValueError:
                continue
            if not title or not abstract:
                continue
            authors = [" ".join((a.findtext(f"{_ATOM}name") or "").split()) for a in entry.findall(f"{_ATOM}author")]
            withdrawn = "withdrawn" in abstract.casefold() or "withdrawn" in title.casefold()
            results.append(ArxivMetadata(parsed.group(1), revision, title, abstract, [a for a in authors if a], published, withdrawn))
        return results

    async def check_html_availability(self, identifier: str, revision: str | None = None) -> tuple[bool, str | None]:
        """Pre-check whether full-text HTML is available on native arXiv or ar5iv."""
        headers = {"User-Agent": "cortex-research/2.0 (+source-precheck)"}
        rev_suffix = revision if revision else ""
        for mode, host in [("native_arxiv_html", "arxiv.org"), ("ar5iv_html", "ar5iv.labs.arxiv.org")]:
            urls = [f"https://{host}/html/{identifier}{rev_suffix}"]
            if rev_suffix:
                urls.append(f"https://{host}/html/{identifier}")
            for url in urls:
                try:
                    sample = await asyncio.to_thread(self._fetch_sample, url, headers)
                    if sample:
                        lower = sample.lower()
                        if "<html" in lower and (
                            "ltx_document" in lower
                            or "<article" in lower
                            or "ltx_page_main" in lower
                        ):
                            return True, mode
                except Exception:
                    continue
        return False, None

    @staticmethod
    def _fetch_sample(url: str, headers: dict[str, str]) -> str | None:
        """Mengambil sampel metadata arXiv untuk melengkapi katalog kategori."""
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    chunks = []
                    total = 0
                    max_sample = 131072  # Read up to 128 KB
                    while total < max_sample:
                        chunk = resp.read(min(32768, max_sample - total))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        total += len(chunk)
                        decoded = b"".join(chunks).decode("utf-8", errors="ignore")
                        lower = decoded.lower()
                        if "<html" in lower and (
                            "ltx_document" in lower
                            or "<article" in lower
                            or "ltx_page_main" in lower
                        ):
                            return decoded
                    return b"".join(chunks).decode("utf-8", errors="ignore")
        except Exception:
            return None
        return None


__all__ = [
    "ALLOWED_CATEGORIES",
    "ARXIV_TAXONOMY",
    "CATEGORY_ALIASES",
    "SYSTEM_CATEGORIES",
    "ArxivCategoryGroup",
    "ArxivLiveMetadataAdapter",
    "ArxivMetadata",
    "ArxivNotFoundError",
    "ArxivReference",
    "ArxivSubcategory",
    "ManualArxivError",
    "WithdrawnConfirmationRequired",
    "parse_arxiv_reference",
    "resolve_catalog_entry",
    "resolve_catalog_key",
]
