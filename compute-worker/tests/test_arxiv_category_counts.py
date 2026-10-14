"""Verifikasi parsing batch RSS, deduplikasi ID, status kosong, dan kelengkapan feed."""

from datetime import date
from urllib.parse import urlsplit

import pytest

from compute_worker.domain.arxiv import ArxivMalformedDataError
from compute_worker.integration.arxiv_daily_count_adapter import ArxivDailyCountAdapter
from compute_worker.integration.arxiv_rss_parser import parse_arxiv_rss


def feed(category: str, items: str) -> bytes:
    """Membentuk contoh RSS mengikuti elemen kanal dan item resmi arXiv."""
    return f"""<rss version="2.0" xmlns:arxiv="http://arxiv.org/schemas/atom"><channel>
      <title>{category} updates on arXiv.org</title><pubDate>Tue, 13 Oct 2026 00:00:00 -0400</pubDate>
      {items}</channel></rss>""".encode()


def item(paper_id: str, category: str, announce_type: str = "new") -> str:
    """Membentuk item contoh dengan GUID versi dan klasifikasi pengumuman resmi."""
    return f"""<item><title>Research item</title><pubDate>Tue, 13 Oct 2026 00:00:00 -0400</pubDate>
      <link>https://arxiv.org/abs/{paper_id}v2</link>
      <description>arXiv:{paper_id}v2 Announce Type: {announce_type}</description>
      <guid isPermaLink="false">oai:arXiv.org:{paper_id}v2</guid>
      <category>{category}</category><arxiv:announce_type>{announce_type}</arxiv:announce_type></item>"""


class RSSFixtureTransport:
    """Menyediakan sampel feed berdasarkan URL tanpa mengganti transport produksi."""

    def __init__(self, feeds: dict[str, bytes]) -> None:
        """Mengikat payload RSS khusus tiap kategori yang diuji."""
        self.feeds = feeds
        self.urls: list[str] = []

    def request_bytes(self, url: str, *, max_bytes: int) -> bytes:
        """Mengembalikan feed kategori yang diminta sambil merekam URL."""
        self.urls.append(url)
        payload = self.feeds[urlsplit(url).path.rsplit("/", 1)[-1]]
        if len(payload) > max_bytes:
            raise AssertionError("fixture exceeds requested byte limit")
        return payload


@pytest.mark.asyncio
async def test_rss_count_deduplicates_canonical_new_ids_and_ignores_revisions():
    """Menghitung union paper pertama dan kategori per-feed tanpa menggandakan versi."""
    shared = item("2601.01234", "cs.AI")
    feeds = {
        "cs.AI": feed("cs.AI", shared + item("2601.05678", "cs.AI", "replace")),
        "cs.LG": feed("cs.LG", item("2601.01234", "cs.LG") + item("2601.09999", "cs.LG", "cross")),
    }
    transport = RSSFixtureTransport(feeds)
    result = await ArxivDailyCountAdapter(rss_transport=transport).count_announcements(("cs.AI", "cs.LG"))
    assert result.announcement_date == date(2026, 10, 13)
    assert result.source_timezone == "America/New_York"
    assert result.total_unique == 1
    assert result.category_counts == {"cs.AI": 1, "cs.LG": 1}
    assert result.data_status == "fresh" and result.is_complete
    assert len(transport.urls) == 2


@pytest.mark.asyncio
async def test_empty_valid_feed_is_no_announcement_with_verified_zero_counts():
    """Membedakan feed kosong yang utuh dari kegagalan atau tanggal sintetis."""
    transport = RSSFixtureTransport({"cs.AI": feed("cs.AI", ""), "cs.LG": feed("cs.LG", "")})
    result = await ArxivDailyCountAdapter(rss_transport=transport).count_announcements(("cs.AI", "cs.LG"))
    assert result.total_unique == 0
    assert result.category_counts == {"cs.AI": 0, "cs.LG": 0}
    assert result.data_status == "no_announcement"
    assert result.announcement_date == date(2026, 10, 13)


@pytest.mark.asyncio
async def test_inconsistent_category_batch_is_rejected_without_partial_result():
    """Menolak kategori silang yang gagal mengembalikan tanggal batch yang sama."""
    ai_feed = feed("cs.AI", item("2601.01234", "cs.AI"))
    lg_feed = feed("cs.LG", item("2601.01234", "cs.LG")).replace(
        b"Tue, 13 Oct 2026", b"Wed, 14 Oct 2026",
    )
    transport = RSSFixtureTransport({"cs.AI": ai_feed, "cs.LG": lg_feed})
    with pytest.raises(ArxivMalformedDataError):
        await ArxivDailyCountAdapter(rss_transport=transport).count_announcements(("cs.AI", "cs.LG"))


def test_rss_parser_rejects_truncated_or_incomplete_feed():
    """Menolak payload yang terpotong atau kehilangan metadata penentu tanggal batch."""
    with pytest.raises(ArxivMalformedDataError):
        parse_arxiv_rss(b"<rss><channel><pubDate>Tue, 13 Oct 2026 00:00:00 -0400</pubDate>")
    with pytest.raises(ArxivMalformedDataError):
        parse_arxiv_rss(b"<rss><channel><item/></channel></rss>")
