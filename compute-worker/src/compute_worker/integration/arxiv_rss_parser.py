"""Parser ketat RSS resmi arXiv untuk batch pengumuman harian."""

import re
from dataclasses import dataclass
from datetime import date
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

from compute_worker.domain.arxiv import ArxivMalformedDataError


_ARXIV_ID = re.compile(
    r"(?:arXiv:|oai:arXiv\.org:|/abs/)(\d{4}\.\d{4,5}|[A-Za-z-]+(?:\.[A-Za-z]{2})?/\d{7})(?:v\d+)?",
    re.IGNORECASE,
)
_ANNOUNCE_TYPE = re.compile(r"Announce Type:\s*([A-Za-z-]+)", re.IGNORECASE)


@dataclass(frozen=True)
class ArxivRSSItem:
    """Menyimpan identitas kanonik, jenis pengumuman, dan kategori sebuah item RSS."""

    paper_id: str
    announce_type: str
    categories: tuple[str, ...]


@dataclass(frozen=True)
class ArxivRSSFeed:
    """Menyimpan tanggal sumber dan item dari satu feed kategori tervalidasi."""

    announcement_date: date
    source_timezone: str
    items: tuple[ArxivRSSItem, ...]


def parse_arxiv_rss(payload: bytes) -> ArxivRSSFeed:
    """Memvalidasi struktur RSS dan membaca tanggal batch serta entri lengkap."""

    try:
        root = ElementTree.fromstring(payload)
        if root.tag != "rss":
            raise ValueError("RSS root is missing")
        channel = root.find("channel")
        if channel is None:
            raise ValueError("RSS channel is missing")
        pub_date_text = (channel.findtext("pubDate") or "").strip()
        pub_date = parsedate_to_datetime(pub_date_text)
        if pub_date is None or pub_date.tzinfo is None:
            raise ValueError("RSS pubDate must include a timezone")
        items: list[ArxivRSSItem] = []
        for element in channel.findall("item"):
            item_pub_date = parsedate_to_datetime((element.findtext("pubDate") or "").strip())
            if item_pub_date is None or item_pub_date.tzinfo is None or item_pub_date.date() != pub_date.date():
                raise ValueError("RSS item date does not match the announcement batch")
            guid = (element.findtext("guid") or "").strip()
            link = (element.findtext("link") or "").strip()
            description = element.findtext("description") or ""
            announce = element.findtext("{http://arxiv.org/schemas/atom}announce_type") or ""
            if not announce:
                match = _ANNOUNCE_TYPE.search(description)
                announce = match.group(1) if match else ""
            identifier = _ARXIV_ID.search(guid) or _ARXIV_ID.search(link) or _ARXIV_ID.search(description)
            categories = tuple(sorted({(value.text or "").strip() for value in element.findall("category")} - {""}))
            if identifier is None or not announce.strip() or not categories:
                raise ValueError("RSS item metadata is incomplete")
            items.append(ArxivRSSItem(identifier.group(1), announce.strip().casefold(), categories))
        return ArxivRSSFeed(pub_date.date(), "America/New_York", tuple(items))
    except (ElementTree.ParseError, TypeError, ValueError, OverflowError) as exc:
        raise ArxivMalformedDataError("Arxiv RSS response is incomplete or invalid") from exc
