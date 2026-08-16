"""Deterministic T03 adapter tests using local Atom fixtures only."""

from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from compute_worker.domain.arxiv import (
    ArxivMalformedDataError,
    ArxivRateLimitError,
    ArxivTimeoutError,
    ArxivUpstreamError,
    ArxivFetchInput,
    SearchInput,
)
from compute_worker.integration.arxiv_adapter import ArxivLiveAdapter, _AllowlistedRedirectHandler
from compute_worker.integration.private_artifact_store import InMemoryPrivateArtifactStore
from compute_worker.service.report_source_resolver import PrivateReportSourceResolver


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

    def __init__(self, payload: bytes, *, url: str | None = None):
        self.payload = payload
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size: int = -1):
        if size < 0:
            return self.payload
        payload, self.payload = self.payload[:size], self.payload[size:]
        return payload

    def geturl(self):
        return self.url or "https://arxiv.org/"


def pdf_fixture(text: str = "Cortex source text for report generation.") -> bytes:
    """Build a deterministic one-page PDF with extractable text."""

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    resources = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode())
    page[NameObject("/Resources")] = resources
    page[NameObject("/Contents")] = writer._add_object(content)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def source_opener(pdf_payload: bytes, *, final_pdf_url: str | None = None):
    """Route metadata and PDF requests to deterministic local fixtures."""

    def opener(request, timeout):
        if "api/query" in request.full_url:
            return Response(atom_feed(count=1), url=request.full_url)
        return Response(pdf_payload, url=final_pdf_url or request.full_url)

    return opener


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


@pytest.mark.asyncio
async def test_fetch_full_text_records_hash_provenance_and_report_readiness():
    pdf_payload = pdf_fixture()
    store = InMemoryPrivateArtifactStore()
    adapter = ArxivLiveAdapter(
        opener=source_opener(pdf_payload),
        min_request_interval_seconds=0,
        artifact_store=store,
    )

    artifact = await adapter.fetch_arxiv(
        ArxivFetchInput(arxiv_id="2608.00001", revision="v1", expected_content="full_text")
    )

    assert artifact.arxiv_id == "2608.00001"
    assert artifact.revision == "v1"
    assert artifact.source_hash == f"sha256:{hashlib.sha256(pdf_payload).hexdigest()}"
    assert artifact.pdf_ref is not None and artifact.pdf_ref.startswith("private://")
    assert artifact.metadata_ref.startswith("private://")
    assert artifact.text_ref is not None and artifact.text_ref.startswith("private://")
    assert artifact.provenance_ref is not None and artifact.provenance_ref.startswith("private://")
    assert store.read(artifact.pdf_ref) == pdf_payload
    assert store.read(artifact.text_ref) == b"Cortex source text for report generation."
    assert not hasattr(artifact, "full_text")
    assert artifact.extraction_status == "ready"
    assert artifact.report_ready is True


@pytest.mark.asyncio
async def test_fetch_full_text_avoids_legacy_provenance_source_hash_collision():
    """A stale source-hash manifest must not block a new private manifest."""

    pdf_payload = pdf_fixture()
    source_hash = f"sha256:{hashlib.sha256(pdf_payload).hexdigest()}"
    legacy_key = (
        "sources/2608.00001/v1/provenance/"
        f"{source_hash.removeprefix('sha256:')}.json"
    )
    store = InMemoryPrivateArtifactStore()
    store.put_immutable(
        key=legacy_key,
        payload=b'{"legacy":true}',
        content_type="application/json",
        metadata={"artifact_kind": "provenance_manifest"},
    )
    adapter = ArxivLiveAdapter(
        opener=source_opener(pdf_payload),
        min_request_interval_seconds=0,
        artifact_store=store,
    )

    artifact = await adapter.fetch_arxiv(
        ArxivFetchInput(arxiv_id="2608.00001", revision="v1", expected_content="full_text")
    )

    assert artifact.provenance_ref != f"private://{legacy_key}"
    manifest_bytes = store.read(artifact.provenance_ref)
    manifest = json.loads(manifest_bytes)
    assert manifest["source_hash"] == source_hash
    assert manifest["paper_revision_id"] == "arxiv:2608.00001v1"
    manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
    assert artifact.provenance_ref.endswith(f"/{manifest_hash}.json")
    bundle = PrivateReportSourceResolver(store).resolve(artifact.provenance_ref)
    assert bundle.source_hash == source_hash
    assert bundle.source_id == "arxiv:2608.00001v1"


@pytest.mark.asyncio
async def test_fetch_metadata_only_hashes_raw_metadata_without_pdf_call():
    metadata_payload = atom_feed(count=1)
    seen_urls: list[str] = []
    store = InMemoryPrivateArtifactStore()

    def opener(request, timeout):
        seen_urls.append(request.full_url)
        if "api/query" not in request.full_url:
            raise AssertionError("metadata-only fetch must not call the PDF endpoint")
        return Response(metadata_payload, url=request.full_url)

    adapter = ArxivLiveAdapter(
        opener=opener,
        min_request_interval_seconds=0,
        artifact_store=store,
    )
    artifact = await adapter.fetch_arxiv(
        ArxivFetchInput(arxiv_id="2608.00001", revision="v1", expected_content="metadata")
    )

    assert seen_urls and all("api/query" in url for url in seen_urls)
    assert artifact.source_hash == f"sha256:{hashlib.sha256(metadata_payload).hexdigest()}"
    assert artifact.source_hash_scope == "metadata"
    assert artifact.pdf_ref is None
    assert artifact.text_ref is None
    assert artifact.report_ready is False
    assert artifact.metadata_ref.startswith("private://")
    assert artifact.provenance_ref is not None and artifact.provenance_ref.startswith("private://")
    assert store.read(artifact.metadata_ref) == metadata_payload


@pytest.mark.asyncio
async def test_fetch_rejects_requested_revision_mismatch_before_pdf_fetch():
    pdf_calls = 0

    def opener(request, timeout):
        nonlocal pdf_calls
        if "api/query" in request.full_url:
            return Response(atom_feed(count=1), url=request.full_url)
        pdf_calls += 1
        return Response(pdf_fixture(), url=request.full_url)

    adapter = ArxivLiveAdapter(
        opener=opener,
        min_request_interval_seconds=0,
        artifact_store=InMemoryPrivateArtifactStore(),
    )
    with pytest.raises(ArxivMalformedDataError, match="did not match"):
        await adapter.fetch_arxiv(
            ArxivFetchInput(arxiv_id="2608.00001", revision="v2", expected_content="full_text")
        )
    assert pdf_calls == 0


@pytest.mark.asyncio
async def test_fetch_rejects_http_downgrade_on_pdf_redirect():
    adapter = ArxivLiveAdapter(
        opener=source_opener(
            pdf_fixture(),
            final_pdf_url="http://arxiv.org/pdf/2608.00001v1",
        ),
        min_request_interval_seconds=0,
        artifact_store=InMemoryPrivateArtifactStore(),
    )

    with pytest.raises(ArxivMalformedDataError, match="redirect left"):
        await adapter.fetch_arxiv(
            ArxivFetchInput(arxiv_id="2608.00001", expected_content="full_text")
        )


@pytest.mark.asyncio
async def test_fetch_rejects_oversized_or_unreadable_pdf():
    oversized = ArxivLiveAdapter(
        opener=source_opener(pdf_fixture()),
        min_request_interval_seconds=0,
        max_pdf_bytes=32,
        artifact_store=InMemoryPrivateArtifactStore(),
    )
    with pytest.raises(ArxivMalformedDataError, match="size limit"):
        await oversized.fetch_arxiv(
            ArxivFetchInput(arxiv_id="2608.00001", expected_content="full_text")
        )

    unreadable = ArxivLiveAdapter(
        opener=source_opener(b"%PDF-not-readable"),
        min_request_interval_seconds=0,
        artifact_store=InMemoryPrivateArtifactStore(),
    )
    with pytest.raises(ArxivMalformedDataError, match="text extraction"):
        await unreadable.fetch_arxiv(
            ArxivFetchInput(arxiv_id="2608.00001", expected_content="full_text")
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["timeout", "upstream"])
async def test_fetch_retries_retryable_source_failures(failure):
    calls = 0
    pdf_payload = pdf_fixture()

    def opener(request, timeout):
        nonlocal calls
        calls += 1
        if calls == 1 and failure == "timeout":
            raise URLError("timed out")
        if calls == 1 and failure == "upstream":
            raise HTTPError(request.full_url, 503, "test", {}, None)
        if "api/query" in request.full_url:
            return Response(atom_feed(count=1), url=request.full_url)
        return Response(pdf_payload, url=request.full_url)

    adapter = ArxivLiveAdapter(
        opener=opener,
        max_retries=1,
        min_request_interval_seconds=0,
        sleeper=lambda delay: None,
        jitter=lambda low, high: 0,
        artifact_store=InMemoryPrivateArtifactStore(),
    )
    artifact = await adapter.fetch_arxiv(
        ArxivFetchInput(arxiv_id="2608.00001", expected_content="full_text")
    )

    assert artifact.report_ready is True
    assert calls == 3
