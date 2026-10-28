"""Pengganti batas HTTP penghitung arXiv untuk harness E2E tanpa jaringan eksternal."""

from unittest.mock import Mock

from compute_worker.integration.arxiv_daily_count_adapter import ArxivDailyCountAdapter


def count_adapter() -> ArxivDailyCountAdapter:
    """Menggunakan parser produksi dengan batch kosong sah pada batas HTTP Atom dan RSS."""
    transport = Mock(_api_url="https://export.arxiv.org/api/query")
    transport._request_bytes.return_value = (
        b'<feed xmlns:os="http://a9.com/-/spec/opensearch/1.1/">'
        b'<os:totalResults>0</os:totalResults></feed>'
    )
    rss = Mock()
    rss.request_bytes.return_value = (
        b'<rss><channel><pubDate>Wed, 28 Oct 2026 00:00:00 -0400</pubDate></channel></rss>'
    )
    return ArxivDailyCountAdapter(transport, rss_transport=rss)
