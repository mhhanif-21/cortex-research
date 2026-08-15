"""Deterministic T03 adapter tests using local Atom fixtures only."""

from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

from compute_worker.domain.arxiv import (
    ArxivMalformedDataError,
    ArxivRateLimitError,
    ArxivTimeoutError,
    ArxivUpstreamError,
    SearchInput,
)
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter, _AllowlistedRedirectHandler


FIXED_NOW = datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc)


def search_input(limit: int = 10) -> SearchInput:
    """Build a complete T02 policy-shaped request for the live adapter."""

    return SearchInput(
        keyword_variant="broad",
        keywords=["transformers"],
        page=1,
        limit=limit,
        query_hash="query-hash",
        query='cat:cs.LG AND all:"transformers"',
        category_key="machine-learning",
        arxiv_category="cs.LG",
        date_from=datetime(2026, 8, 14, 12, 0, tzinfo=timezone.utc),
        date_to=FIXED_NOW,
    )


def atom_entry(
    index: int,
    *,
    revision: str = "v1",
    malformed: bool = False,
    pdf_url: str | None = None,
) -> str:
    """Create one local Atom entry with all IC-ARXIV required fields."""

    arxiv_id = f"2608.{index:05d}"
    if malformed:
        return f"<entry><id>bad-{index}</id></entry>"
    pdf_href = pdf_url or f"https://arxiv.org/pdf/{arxiv_id}{revision}"
    return f"""
    <entry>
      <id>https://arxiv.org/abs/{arxiv_id}{revision}</id>
      <title>Test transformer paper {index}</title>
      <summary>Abstract for test paper {index}.</summary>
      <published>2026-08-15T10:00:00Z</published>
      <updated>2026-08-15T11:00:00Z</updated>
      <author><name>Author {index}</name></author>
      <category term="cs.LG" />
      <link rel="alternate" type="text/html" href="https://arxiv.org/abs/{arxiv_id}{revision}" />
      <link title="pdf" type="application/pdf" href="{pdf_href}" />
    </entry>
    """


def atom_feed(
    count: int = 10,
    *,
    malformed_index: int | None = None,
    pdf_url: str | None = None,
) -> bytes:
    """Create a deterministic Atom feed fixture without live provider access."""

    entries = "".join(
        atom_entry(index, malformed=index == malformed_index, pdf_url=pdf_url)
        for index in range(1, count + 1)
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>Arxiv test fixture</title>{entries}
    </feed>""".encode()


class Response:
    """Minimal urlopen response fixture."""

    status = 200

    def __init__(self, payload: bytes):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


@pytest.mark.asyncio
async def test_live_adapter_parses_ten_realistic_candidates():
    seen = []

    def opener(request, timeout):
        seen.append((request.full_url, request.headers["User-agent"], timeout))
        return Response(atom_feed())

    adapter = ArxivLiveAdapter(opener=opener, min_request_interval_seconds=0)
    output = await adapter.search_arxiv(search_input())

    assert len(output.candidates) == 10
    assert output.candidates[0].arxiv_id == "2608.00001"
    assert output.candidates[0].revision == "v1"
    assert output.candidates[0].authors == ["Author 1"]
    assert output.candidates[0].categories == ["cs.LG"]
    assert output.candidates[0].pdf_url.endswith("v1")
    assert output.candidates[0].search_rank == 1
    assert "max_results=10" in seen[0][0]
    assert seen[0][2] == 10.0


@pytest.mark.asyncio
async def test_malformed_entry_is_terminal_and_not_fabricated():
    adapter = ArxivLiveAdapter(opener=lambda request, timeout: Response(atom_feed(malformed_index=1)), min_request_interval_seconds=0)

    with pytest.raises(ArxivMalformedDataError) as exc_info:
        await adapter.search_arxiv(search_input())

    assert exc_info.value.retryable is False


@pytest.mark.asyncio
@pytest.mark.parametrize("code, error_type", [(429, ArxivRateLimitError), (503, ArxivUpstreamError), (408, ArxivTimeoutError)])
async def test_http_error_taxonomy_is_explicit(code, error_type):
    calls = 0

    def opener(request, timeout):
        nonlocal calls
        calls += 1
        raise HTTPError(request.full_url, code, "test", {}, None)

    adapter = ArxivLiveAdapter(
        opener=opener,
        max_retries=1,
        min_request_interval_seconds=0,
        sleeper=lambda delay: None,
        jitter=lambda low, high: 0,
    )

    with pytest.raises(error_type) as exc_info:
        await adapter.search_arxiv(search_input())

    assert exc_info.value.retryable is True
    assert calls == 2


@pytest.mark.asyncio
async def test_timeout_and_upstream_url_errors_are_retryable():
    calls = 0

    def opener(request, timeout):
        nonlocal calls
        calls += 1
        raise URLError("timed out")

    adapter = ArxivLiveAdapter(
        opener=opener,
        max_retries=1,
        min_request_interval_seconds=0,
        sleeper=lambda delay: None,
        jitter=lambda low, high: 0,
    )

    with pytest.raises(ArxivTimeoutError):
        await adapter.search_arxiv(search_input())
    assert calls == 2


def test_adapter_rejects_non_arxiv_endpoint():
    with pytest.raises(ValueError):
        ArxivLiveAdapter(api_url="https://evil.example/api")

    with pytest.raises(ValueError):
        ArxivLiveAdapter(api_url="http://arxiv.org/api/query")


def test_redirect_handler_rejects_same_host_http_downgrade():
    handler = _AllowlistedRedirectHandler()

    with pytest.raises(URLError, match="HTTPS allowlist"):
        handler.redirect_request(
            Request("https://export.arxiv.org/api/query"),
            None,
            302,
            "Found",
            {},
            "http://arxiv.org/api/query",
        )


@pytest.mark.asyncio
async def test_parser_rejects_http_pdf_downgrade():
    adapter = ArxivLiveAdapter(
        opener=lambda request, timeout: Response(
            atom_feed(pdf_url="http://arxiv.org/pdf/2608.00001v1")
        ),
        min_request_interval_seconds=0,
    )

    with pytest.raises(ArxivMalformedDataError, match="allowlisted PDF URL"):
        await adapter.search_arxiv(search_input())
