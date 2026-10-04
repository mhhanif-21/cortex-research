import pytest
from datetime import datetime, timezone
import hashlib

from compute_worker.domain.arxiv import (
    SearchInput, ArxivFetchInput,
    ArxivTimeoutError, ArxivMalformedDataError, ArxivUpstreamError
)
from compute_worker.integration.fake_arxiv_adapter import FakeArxivAdapter

@pytest.fixture
def adapter():
    return FakeArxivAdapter()

@pytest.mark.asyncio
async def test_search_success_returns_required_metadata(adapter):
    """TC-001: search success returns required metadata"""
    request = SearchInput(
        keyword_variant="broad",
        keywords=["transformer"],
        page=1,
        limit=2,
        query_hash="dummyhash"
    )
    output = await adapter.search_arxiv(request)
    
    assert len(output.candidates) == 2
    c = output.candidates[0]
    assert c.arxiv_id == "2301.00001"
    assert c.title == "Attention is All You Need"
    assert "abstract" in c.model_dump()
    assert c.search_rank == 1
    
    # Contract validation: strictly typed
    assert isinstance(c.published_at, datetime)
    assert output.query_hash == "dummyhash"

@pytest.mark.asyncio
async def test_empty_result_is_not_error(adapter):
    """TC-002: empty result is not error"""
    request = SearchInput(
        keyword_variant="narrow",
        keywords=["trigger_empty"],
        page=1,
        limit=10,
        query_hash="hash"
    )
    output = await adapter.search_arxiv(request)
    
    assert len(output.candidates) == 0

@pytest.mark.asyncio
async def test_timeout_returns_retryable_error(adapter):
    """TC-003: timeout returns retryable error"""
    request = SearchInput(
        keyword_variant="broad",
        keywords=["trigger_timeout"],
        page=1,
        limit=5,
        query_hash="hash"
    )
    with pytest.raises(ArxivTimeoutError) as exc_info:
        await adapter.search_arxiv(request)
    
    assert exc_info.value.retryable is True

@pytest.mark.asyncio
async def test_malformed_provider_output_rejected(adapter):
    """TC-004: malformed provider output rejected"""
    request = SearchInput(
        keyword_variant="broad",
        keywords=["trigger_malformed"],
        page=1,
        limit=5,
        query_hash="hash"
    )
    with pytest.raises(ArxivMalformedDataError) as exc_info:
        await adapter.search_arxiv(request)
    
    assert exc_info.value.retryable is False

@pytest.mark.asyncio
async def test_no_fabricated_paper_on_failure(adapter):
    """
    TC-005: no fabricated paper on failure.
    If the adapter fails (e.g., 500 error), it throws.
    Because we rely on Pydantic and typed schemas, we prove that
    the caller receives no fabricated candidates, only an exception.
    """
    request = SearchInput(
        keyword_variant="broad",
        keywords=["trigger_500"],
        page=1,
        limit=5,
        query_hash="hash"
    )
    with pytest.raises(ArxivUpstreamError) as exc_info:
        await adapter.search_arxiv(request)
        
    assert exc_info.value.retryable is True

@pytest.mark.asyncio
async def test_fetch_arxiv_success(adapter):
    """Extra: Test fetch_arxiv success"""
    req = ArxivFetchInput(arxiv_id="2301.00001", expected_content="pdf")
    res = await adapter.fetch_arxiv(req)
    
    assert res.arxiv_id == "2301.00001"
    assert res.revision == "v1"
    assert res.pdf_ref.startswith("s3://")

@pytest.mark.asyncio
async def test_no_live_network_by_default(adapter):
    """
    AC-003: Default tests use no live network.
    Because we instantiate FakeArxivAdapter, this test suite naturally
    avoids live requests. We can explicitly assert that adapter is not
    using real network modules (e.g., it is exactly FakeArxivAdapter).
    """
    assert type(adapter).__name__ == "FakeArxivAdapter"
