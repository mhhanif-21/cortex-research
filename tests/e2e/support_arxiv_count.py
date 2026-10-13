"""Pengganti batas HTTP penghitung arXiv untuk harness E2E tanpa jaringan eksternal."""

from unittest.mock import Mock

from compute_worker.integration.arxiv_daily_count_adapter import ArxivDailyCountAdapter


def count_adapter() -> ArxivDailyCountAdapter:
    """Menggunakan parser dan kueri produksi dengan respons Atom nol yang sah di batas HTTP."""
    transport = Mock(_api_url="https://export.arxiv.org/api/query")
    transport._request_bytes.return_value = (
        b'<feed xmlns:os="http://a9.com/-/spec/opensearch/1.1/">'
        b'<os:totalResults>0</os:totalResults></feed>'
    )
    return ArxivDailyCountAdapter(transport)
