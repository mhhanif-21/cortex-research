import asyncio
from unittest.mock import patch
import pytest

from core_service.infrastructure.manual_arxiv_runtime import ArxivLiveMetadataAdapter


class MockHttpStream:
    def __init__(self, data: bytes, status: int = 200):
        self._data = data
        self._pos = 0
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            res = self._data[self._pos:]
            self._pos = len(self._data)
            return res
        res = self._data[self._pos : self._pos + size]
        self._pos += len(res)
        return res


@pytest.mark.asyncio
async def test_html_detection_with_large_head_section():
    adapter = ArxivLiveMetadataAdapter()

    # Simulate realistic arXiv HTML: 28KB head (MathJax, CSS) then <article class="ltx_document">
    head_padding = "<!-- mathjax and metadata -->\n" * 900  # ~27KB
    body = """<!DOCTYPE html>
<html>
<head>
""" + head_padding + """
</head>
<body class="ltx_page_main">
<article class="ltx_document">
<h1>Sample Title</h1>
<p>Content</p>
</article>
</body>
</html>"""
    html_bytes = body.encode("utf-8")
    assert len(html_bytes) > 26000

    def fake_urlopen(req, timeout=10):
        return MockHttpStream(html_bytes, status=200)

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        has_html, mode = await adapter.check_html_availability("2401.12345", "v1")
        assert has_html is True
        assert mode == "native_arxiv_html"


@pytest.mark.asyncio
async def test_html_detection_fails_on_ar5iv_error_page():
    adapter = ArxivLiveMetadataAdapter()

    # Simulate ar5iv 200 response for unbuilt paper (no ltx_document, no article, no ltx_page_main)
    error_page = """<!DOCTYPE html>
<html>
<head><title>ar5iv - not available</title></head>
<body>
<div class="error-container">
<h1>HTML paper is not yet generated</h1>
<p>Please check back later or read the PDF.</p>
</div>
</body>
</html>"""
    error_bytes = error_page.encode("utf-8")

    def fake_urlopen(req, timeout=10):
        import urllib.error
        if "arxiv.org" in req.full_url and "ar5iv" not in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        return MockHttpStream(error_bytes, status=200)

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        has_html, mode = await adapter.check_html_availability("0704.0003", None)
        assert has_html is False
        assert mode is None


@pytest.mark.asyncio
async def test_html_detection_fallback_to_unversioned():
    adapter = ArxivLiveMetadataAdapter()

    body = """<!DOCTYPE html>
<html>
<head><title>Paper</title></head>
<body class="ltx_page_main">
<article class="ltx_document"><h1>Paper</h1></article>
</body>
</html>"""
    html_bytes = body.encode("utf-8")

    def fake_urlopen(req, timeout=10):
        import urllib.error
        # Versioned URL 404s, but unversioned returns 200
        if "v1" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        return MockHttpStream(html_bytes, status=200)

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        has_html, mode = await adapter.check_html_availability("2312.00752", "v1")
        assert has_html is True
        assert mode == "native_arxiv_html"
