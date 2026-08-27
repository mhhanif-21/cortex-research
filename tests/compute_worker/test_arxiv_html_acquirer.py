"""Tests for the HTML-only report source acquisition boundary."""

from __future__ import annotations

from collections.abc import Iterator
from email.message import Message
from urllib.error import HTTPError

import pytest

from compute_worker.integration.arxiv_html_acquirer import (
    ArxivFullTextHtmlAcquirer,
    FullTextHtmlUnavailableError,
)


FULL_TEXT_HTML = """
<!doctype html>
<html>
  <head><title>Structured Paper</title></head>
  <body>
    <article class="ltx_document">
      <h1>Structured Paper</h1>
      <section><h2>Introduction</h2><p>{body}</p></section>
    </article>
  </body>
</html>
""".format(body="source grounded text " * 80)

ABSTRACT_PAGE_HTML = """
<!doctype html>
<html><head><title>arXiv abstract</title></head>
<body><h1>Structured Paper</h1><p>Short abstract only.</p></body></html>
"""


class FakeResponse:
    """Small context-managed HTTP response for deterministic acquisition tests."""

    def __init__(
        self,
        *,
        body: str,
        final_url: str,
        content_type: str = "text/html; charset=utf-8",
        content_length: int | None = None,
        status: int = 200,
    ) -> None:
        self._body = body.encode("utf-8")
        self._cursor = 0
        self.status = status
        self._final_url = final_url
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.headers["Content-Length"] = str(content_length if content_length is not None else len(self._body))

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, _exc_type: object, _exc: object, _traceback: object) -> bool:
        return False

    def geturl(self) -> str:
        return self._final_url

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            size = len(self._body) - self._cursor
        chunk = self._body[self._cursor : self._cursor + size]
        self._cursor += len(chunk)
        return chunk


class SequenceOpener:
    """Inject a finite response sequence and capture outbound URLs."""

    def __init__(self, responses: list[FakeResponse | BaseException]) -> None:
        self._responses: Iterator[FakeResponse | BaseException] = iter(responses)
        self.urls: list[str] = []

    def __call__(self, request: object, *, timeout: float) -> FakeResponse:
        del timeout
        self.urls.append(str(getattr(request, "full_url")))
        response = next(self._responses)
        if isinstance(response, BaseException):
            raise response
        return response


def _redirect(location: str) -> HTTPError:
    headers = Message()
    headers["Location"] = location
    return HTTPError("https://arxiv.org/html/2401.12345v2", 302, "redirect", headers, None)


@pytest.mark.asyncio
async def test_native_html_is_used_when_it_is_valid() -> None:
    opener = SequenceOpener(
        [
            FakeResponse(
                body=FULL_TEXT_HTML,
                final_url="https://arxiv.org/html/2401.12345v2",
            )
        ]
    )
    acquirer = ArxivFullTextHtmlAcquirer(opener=opener)

    result = await acquirer.acquire("2401.12345v2")

    assert result.source_mode == "native_arxiv_html"
    assert result.final_url == "https://arxiv.org/html/2401.12345v2"
    assert result.content_hash.startswith("sha256:")
    assert opener.urls == ["https://arxiv.org/html/2401.12345v2"]


@pytest.mark.asyncio
async def test_invalid_native_html_falls_back_to_valid_ar5iv_html() -> None:
    opener = SequenceOpener(
        [
            FakeResponse(
                body=ABSTRACT_PAGE_HTML,
                final_url="https://arxiv.org/html/2401.12345v2",
            ),
            FakeResponse(
                body=FULL_TEXT_HTML,
                final_url="https://ar5iv.labs.arxiv.org/html/2401.12345v2",
            ),
        ]
    )
    acquirer = ArxivFullTextHtmlAcquirer(opener=opener)

    result = await acquirer.acquire("2401.12345v2")

    assert result.source_mode == "ar5iv_html"
    assert opener.urls == [
        "https://arxiv.org/html/2401.12345v2",
        "https://ar5iv.labs.arxiv.org/html/2401.12345v2",
    ]


@pytest.mark.asyncio
async def test_dual_html_failure_rejects_before_any_llm_boundary() -> None:
    opener = SequenceOpener(
        [
            FakeResponse(
                body=ABSTRACT_PAGE_HTML,
                final_url="https://arxiv.org/html/2401.12345v2",
            ),
            FakeResponse(
                body=ABSTRACT_PAGE_HTML,
                final_url="https://ar5iv.labs.arxiv.org/html/2401.12345v2",
            ),
        ]
    )
    acquirer = ArxivFullTextHtmlAcquirer(opener=opener)

    with pytest.raises(FullTextHtmlUnavailableError) as error:
        await acquirer.acquire("2401.12345v2")

    assert error.value.code == "FULL_TEXT_HTML_UNAVAILABLE"
    assert [attempt.source_mode for attempt in error.value.attempts] == [
        "native_arxiv_html",
        "ar5iv_html",
    ]
    assert error.value.llm_requests_used == 0
    assert all("/pdf/" not in url and ".pdf" not in url for url in opener.urls)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "unsafe_location",
    [
        "https://attacker.example/html/2401.12345v2",
        "https://127.0.0.1/html/2401.12345v2",
    ],
)
async def test_unsafe_native_redirect_is_not_followed_and_ar5iv_can_recover(
    unsafe_location: str,
) -> None:
    opener = SequenceOpener(
        [
            _redirect(unsafe_location),
            FakeResponse(
                body=FULL_TEXT_HTML,
                final_url="https://ar5iv.labs.arxiv.org/html/2401.12345v2",
            ),
        ]
    )
    acquirer = ArxivFullTextHtmlAcquirer(opener=opener)

    result = await acquirer.acquire("2401.12345v2")

    assert result.source_mode == "ar5iv_html"
    assert opener.urls == [
        "https://arxiv.org/html/2401.12345v2",
        "https://ar5iv.labs.arxiv.org/html/2401.12345v2",
    ]
    assert all("attacker.example" not in url and "127.0.0.1" not in url for url in opener.urls)


@pytest.mark.asyncio
async def test_response_for_a_different_paper_is_invalid_and_uses_ar5iv() -> None:
    opener = SequenceOpener(
        [
            FakeResponse(
                body=FULL_TEXT_HTML,
                final_url="https://arxiv.org/html/9999.99999v1",
            ),
            FakeResponse(
                body=FULL_TEXT_HTML,
                final_url="https://ar5iv.labs.arxiv.org/html/2401.12345v2",
            ),
        ]
    )
    acquirer = ArxivFullTextHtmlAcquirer(opener=opener)

    result = await acquirer.acquire("2401.12345v2")

    assert result.source_mode == "ar5iv_html"


@pytest.mark.asyncio
async def test_oversized_native_response_is_rejected_without_pdf_fallback() -> None:
    opener = SequenceOpener(
        [
            FakeResponse(
                body=FULL_TEXT_HTML,
                final_url="https://arxiv.org/html/2401.12345v2",
                content_length=10_000,
            ),
            FakeResponse(
                body=FULL_TEXT_HTML,
                final_url="https://ar5iv.labs.arxiv.org/html/2401.12345v2",
            ),
        ]
    )
    acquirer = ArxivFullTextHtmlAcquirer(opener=opener, max_bytes=4_096)

    result = await acquirer.acquire("2401.12345v2")

    assert result.source_mode == "ar5iv_html"
    assert all("/pdf/" not in url and ".pdf" not in url for url in opener.urls)


@pytest.mark.asyncio
async def test_non_html_native_response_is_rejected_and_ar5iv_can_recover() -> None:
    opener = SequenceOpener(
        [
            FakeResponse(
                body=FULL_TEXT_HTML,
                final_url="https://arxiv.org/html/2401.12345v2",
                content_type="application/json",
            ),
            FakeResponse(
                body=FULL_TEXT_HTML,
                final_url="https://ar5iv.labs.arxiv.org/html/2401.12345v2",
            ),
        ]
    )
    acquirer = ArxivFullTextHtmlAcquirer(opener=opener)

    result = await acquirer.acquire("2401.12345v2")

    assert result.source_mode == "ar5iv_html"
    assert opener.urls == [
        "https://arxiv.org/html/2401.12345v2",
        "https://ar5iv.labs.arxiv.org/html/2401.12345v2",
    ]
