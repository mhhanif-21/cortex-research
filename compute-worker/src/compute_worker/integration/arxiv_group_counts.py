"""Menghitung delapan domain dari union ID pengumuman baru arsip resmi arXiv."""
import asyncio
from dataclasses import dataclass
from datetime import date
from contracts.arxiv_catalog import ARXIV_TAXONOMY
from compute_worker.domain.arxiv import ArxivMalformedDataError
from compute_worker.integration.arxiv_rss_parser import parse_arxiv_rss


@dataclass(frozen=True)
class ArxivGroupCounts:
    """Snapshot lengkap domain utama dengan deduplikasi global dan tanggal sumber."""
    announcement_date: date
    total_unique: int
    groups: dict[str, int]


async def count_groups(transport) -> ArxivGroupCounts:
    """Membaca setiap arsip sekali dan menolak feed yang berpotensi terpotong."""
    by_group = {group.key: {item.arxiv_category.split('.')[0] for item in group.subcategories}
                for group in ARXIV_TAXONOMY}
    archives = sorted(set().union(*by_group.values()))
    ids_by_archive = {}
    dates = set()
    for archive in archives:
        payload = await asyncio.to_thread(transport.request_bytes,
            f"https://rss.arxiv.org/rss/{archive}", max_bytes=8_000_000)
        feed = parse_arxiv_rss(payload)
        # RSS membatasi hasil; jumlah pada batas tidak boleh dianggap cakupan lengkap.
        if len(feed.items) >= 2000:
            raise ArxivMalformedDataError("Arxiv archive feed may be truncated")
        if any(not any(code.split('.')[0] == archive for code in item.categories) for item in feed.items):
            raise ArxivMalformedDataError("Arxiv archive feed has foreign category metadata")
        dates.add(feed.announcement_date)
        ids_by_archive[archive] = {item.paper_id for item in feed.items if item.announce_type == "new"}
    if len(dates) != 1:
        raise ArxivMalformedDataError("Arxiv archive announcement dates do not match")
    groups = {key: len(set().union(*(ids_by_archive[archive] for archive in codes)))
              for key, codes in by_group.items()}
    return ArxivGroupCounts(dates.pop(), len(set().union(*ids_by_archive.values())), groups)
