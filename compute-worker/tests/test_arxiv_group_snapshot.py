"""Verifikasi snapshot delapan domain dengan batas provider terisolasi."""
from datetime import date
from urllib.parse import urlsplit
import pytest
from contracts.arxiv_catalog import ARXIV_TAXONOMY
from compute_worker.integration.arxiv_group_counts import count_groups
from compute_worker.domain.arxiv import ArxivMalformedDataError


class _Transport:
    """Menyediakan RSS setiap arsip tanpa mengganti parser atau agregator production."""
    def __init__(self, *, mismatch=False):
        """Mengikat skenario batch tidak konsisten dan pencatatan request."""
        self.urls = []
        self.mismatch = mismatch

    def request_bytes(self, url, *, max_bytes):
        """Membangun feed valid yang mencakup arsip yang diminta."""
        self.urls.append(url)
        archive = urlsplit(url).path.rsplit('/', 1)[-1]
        code = next(item.arxiv_category for group in ARXIV_TAXONOMY
                    for item in group.subcategories if item.arxiv_category.split('.')[0] == archive)
        day = 'Wed, 14 Oct 2026' if self.mismatch and archive == 'stat' else 'Tue, 13 Oct 2026'
        return f"""<rss xmlns:arxiv="http://arxiv.org/schemas/atom"><channel>
          <pubDate>{day} 00:00:00 -0400</pubDate><item><pubDate>{day} 00:00:00 -0400</pubDate>
          <guid>oai:arXiv.org:2610.00001v1</guid><category>{code}</category>
          <arxiv:announce_type>new</arxiv:announce_type></item></channel></rss>""".encode()


@pytest.mark.asyncio
async def test_group_snapshot_deduplicates_domains_and_global_union():
    """Satu ID lintas arsip dihitung sekali secara global tetapi tersedia pada tiap domain."""
    transport = _Transport()
    batch = await count_groups(transport)
    assert len(batch.groups) == 8
    assert all(count == 1 for count in batch.groups.values())
    assert batch.total_unique == 1
    assert batch.announcement_date == date(2026, 10, 13)
    assert len(transport.urls) == len(set(transport.urls))


@pytest.mark.asyncio
async def test_group_snapshot_rejects_mismatched_source_dates():
    """Batch tanggal berbeda tidak dipublikasikan sebagai snapshot global lengkap."""
    with pytest.raises(ArxivMalformedDataError):
        await count_groups(_Transport(mismatch=True))


@pytest.mark.asyncio
async def test_snapshot_cache_reuses_batch_between_callers(db_pool):
    """Dua pemanggil memakai satu hasil provider global pada jam yang sama."""
    from datetime import datetime, timezone
    from compute_worker.integration.arxiv_group_counts import ArxivGroupCounts
    from compute_worker.service.arxiv_group_snapshot import refresh_group_snapshot
    await db_pool.execute("DELETE FROM arxiv_group_snapshots")
    class Adapter:
        """Menghitung panggilan batas provider untuk memeriksa reuse cache nyata."""
        calls = 0

        async def count_group_announcements(self):
            """Mengembalikan satu batch domain lengkap kepada persistensi production."""
            self.calls += 1
            return ArxivGroupCounts(date(2026, 10, 28), 1, {group.key: 1 for group in ARXIV_TAXONOMY})
    adapter = Adapter()
    now = datetime(2026, 10, 28, 12, tzinfo=timezone.utc)
    await refresh_group_snapshot(db_pool, adapter, lambda: now)
    await refresh_group_snapshot(db_pool, adapter, lambda: now)
    assert adapter.calls == 1
    assert await db_pool.fetchval("SELECT total_unique FROM arxiv_group_snapshots WHERE id=1") == 1


@pytest.mark.asyncio
async def test_group_snapshot_rejects_potentially_truncated_feed():
    """Jumlah pada cap resmi RSS ditolak agar feed parsial tidak menjadi total palsu."""
    class CappedTransport(_Transport):
        """Menyediakan feed penuh pada batas dua ribu item untuk parser asli."""
        def request_bytes(self, url, *, max_bytes):
            """Mengulang elemen RSS sah sampai jumlahnya mencapai cap sumber."""
            payload = super().request_bytes(url, max_bytes=max_bytes)
            start = payload.index(b'<item>')
            end = payload.index(b'</item>') + len(b'</item>')
            return payload[:start] + payload[start:end] * 2000 + payload[end:]
    with pytest.raises(ArxivMalformedDataError, match='truncated'):
        await count_groups(CappedTransport())
