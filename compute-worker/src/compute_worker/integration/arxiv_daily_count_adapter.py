"""Adapter untuk batch pengumuman RSS arXiv dan penghitung API legacy."""

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from urllib.parse import urlencode
from xml.etree import ElementTree

from contracts.arxiv_count_scheduling import ARXIV_CATEGORY_PATTERN
from contracts.daily_scheduling import resolve_user_timezone
from compute_worker.domain.arxiv import ArxivMalformedDataError
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter
from compute_worker.integration.arxiv_rss_parser import parse_arxiv_rss
from compute_worker.integration.arxiv_rss_transport import ArxivRSSHTTPTransport


@dataclass(frozen=True)
class ArxivAnnouncementCounts:
    """Hasil lengkap satu batch RSS beserta tanggal dan status pengumumannya."""

    announcement_date: date
    source_timezone: str
    total_unique: int
    category_counts: dict[str, int]
    data_status: Literal["fresh", "no_announcement"]
    is_complete: bool


class ArxivDailyCountAdapter:
    """Mengambil hitungan batch RSS dan mempertahankan API hitungan submittedDate legacy."""

    def __init__(
        self, transport: ArxivLiveAdapter | None = None, *, rss_transport: ArxivRSSHTTPTransport | None = None,
    ) -> None:
        """Mengikat transport HTTPS kanonik dengan retry dan batas laju bawaan."""
        self._transport = transport
        self._rss_transport = rss_transport or ArxivRSSHTTPTransport()

    async def count_group_announcements(self):
        """Mengambil snapshot delapan domain memakai transport terbatas yang sama."""
        from compute_worker.integration.arxiv_group_counts import count_groups
        return await count_groups(self._rss_transport)

    async def count_announcements(self, codes: tuple[str, ...]) -> ArxivAnnouncementCounts:
        """Menghitung union ID paper baru dari seluruh RSS kategori yang tervalidasi."""
        normalized = tuple(sorted(set(codes)))
        if not normalized or any(not ARXIV_CATEGORY_PATTERN.fullmatch(code) for code in normalized):
            raise ArxivMalformedDataError("Arxiv count categories are invalid")
        feeds = []
        for code in normalized:
            url = f"https://rss.arxiv.org/rss/{code}"
            payload = await asyncio.to_thread(
                self._rss_transport.request_bytes, url, max_bytes=2_000_000,
            )
            feed = parse_arxiv_rss(payload)
            if any(code not in item.categories for item in feed.items):
                raise ArxivMalformedDataError("Arxiv RSS item does not match its requested category")
            feeds.append((code, feed))
        dates = {feed.announcement_date for _, feed in feeds}
        zones = {feed.source_timezone for _, feed in feeds}
        if len(dates) != 1 or len(zones) != 1:
            raise ArxivMalformedDataError("Arxiv category RSS batches are inconsistent")
        category_ids: dict[str, set[str]] = {code: set() for code in normalized}
        all_ids: set[str] = set()
        # Jenis new menandai paper yang pertama kali diumumkan; versi pengganti dan cross-list dikecualikan.
        for code, feed in feeds:
            for item in feed.items:
                if item.announce_type == "new":
                    category_ids[code].add(item.paper_id)
                    all_ids.add(item.paper_id)
        return ArxivAnnouncementCounts(
            announcement_date=next(iter(dates)),
            source_timezone=next(iter(zones)),
            total_unique=len(all_ids),
            category_counts={code: len(ids) for code, ids in category_ids.items()},
            data_status="fresh" if all_ids else "no_announcement",
            is_complete=True,
        )

    async def count_today(self, codes: tuple[str, ...], local_date: date, tz_name: str) -> int:
        """Menghitung paper unik pada hari lokal pengguna dengan kategori aktif tervalidasi."""
        if not codes or any(not ARXIV_CATEGORY_PATTERN.fullmatch(code) for code in codes):
            raise ArxivMalformedDataError("Arxiv count categories are invalid")
        zone = resolve_user_timezone(tz_name)
        start = datetime.combine(local_date, time.min, tzinfo=zone).astimezone(timezone.utc)
        end = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
        # API arXiv menerima batas inklusif dalam menit; kurangi satu menit dari tengah malam berikutnya.
        union = " OR ".join(f"cat:{code}" for code in sorted(set(codes)))
        query = f"({union}) AND submittedDate:[{start:%Y%m%d%H%M} TO {end - timedelta(minutes=1):%Y%m%d%H%M}]"
        transport = self._transport or ArxivLiveAdapter()
        url = transport._api_url + "?" + urlencode({
            "search_query": query, "start": 0, "max_results": 1,
        })
        payload = await asyncio.to_thread(
            transport._request_bytes, url, accept="application/atom+xml", max_bytes=1_000_000,
        )
        try:
            root = ElementTree.fromstring(payload)
            for entry in root.findall("{http://www.w3.org/2005/Atom}entry"):
                identifier = entry.findtext("{http://www.w3.org/2005/Atom}id", default="")
                title = entry.findtext("{http://www.w3.org/2005/Atom}title", default="")
                if "/api/errors" in identifier or title.strip().casefold() == "error":
                    raise ValueError("Arxiv returned an error feed")
            total = root.find("{http://a9.com/-/spec/opensearch/1.1/}totalResults")
            if total is None or total.text is None or not total.text.strip().isdigit():
                raise ValueError("missing non-negative totalResults")
            return int(total.text.strip())
        except (ElementTree.ParseError, ValueError) as exc:
            raise ArxivMalformedDataError("Arxiv daily count response is invalid") from exc
