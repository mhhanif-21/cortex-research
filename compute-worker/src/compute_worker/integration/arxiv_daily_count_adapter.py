"""Pembaca total unik arXiv melalui kueri gabungan kategori dan batas tanggal GMT."""

import asyncio
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlencode
from xml.etree import ElementTree

from contracts.arxiv_count_scheduling import ARXIV_CATEGORY_PATTERN
from contracts.daily_scheduling import resolve_user_timezone
from compute_worker.domain.arxiv import ArxivMalformedDataError
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter


class ArxivDailyCountAdapter:
    """Mengambil OpenSearch totalResults tanpa paginasi atau penjumlahan kategori tumpang tindih."""

    def __init__(self, transport: ArxivLiveAdapter | None = None) -> None:
        """Mengikat transport HTTPS kanonik dengan retry dan batas laju bawaan."""
        self._transport = transport or ArxivLiveAdapter()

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
        url = self._transport._api_url + "?" + urlencode({
            "search_query": query, "start": 0, "max_results": 1,
        })
        payload = await asyncio.to_thread(
            self._transport._request_bytes, url, accept="application/atom+xml", max_bytes=1_000_000,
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
