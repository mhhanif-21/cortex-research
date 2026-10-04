from datetime import datetime, timezone
import uuid
import asyncio

from compute_worker.domain.arxiv import (
    ArxivPort, SearchInput, SearchOutput, RawCandidate,
    ArxivFetchInput, SourceArtifact,
    ArxivTimeoutError, ArxivUpstreamError, ArxivMalformedDataError
)

class FakeArxivAdapter(ArxivPort):
    """
    Deterministic fake adapter for testing tool contracts without a live network.
    Uses keywords to trigger specific fixture responses.
    This enforces the 'no fabrication' rule by only yielding strict Pydantic objects.
    """
    
    async def search_arxiv(self, request: SearchInput) -> SearchOutput:
        # Simulate network latency
        await asyncio.sleep(0.01)
        
        keywords = request.keywords
        
        # TC-003: Timeout
        if "trigger_timeout" in keywords:
            raise ArxivTimeoutError()
            
        # TC-004: Malformed Data
        if "trigger_malformed" in keywords:
            raise ArxivMalformedDataError()
            
        # TC-00x: Upstream 5xx
        if "trigger_500" in keywords:
            raise ArxivUpstreamError()
            
        # TC-002: Empty result
        if "trigger_empty" in keywords:
            return SearchOutput(
                candidates=[],
                query_hash=request.query_hash,
                fetched_at=datetime.now(timezone.utc)
            )
            
        # TC-001: Success
        return SearchOutput(
            candidates=[
                RawCandidate(
                    arxiv_id="2301.00001",
                    revision="v1",
                    title="Attention is All You Need",
                    abstract="The dominant sequence transduction models are based on complex recurrent or convolutional neural networks...",
                    published_at=datetime(2023, 1, 1, tzinfo=timezone.utc),
                    source_url="https://arxiv.org/abs/2301.00001",
                    search_rank=1
                ),
                RawCandidate(
                    arxiv_id="2302.00002",
                    revision="v2",
                    title="BERT: Pre-training of Deep Bidirectional Transformers",
                    abstract="We introduce a new language representation model called BERT...",
                    published_at=datetime(2023, 2, 1, tzinfo=timezone.utc),
                    source_url="https://arxiv.org/abs/2302.00002",
                    search_rank=2
                )
            ][:request.limit],
            query_hash=request.query_hash,
            fetched_at=datetime.now(timezone.utc)
        )

    async def fetch_arxiv(self, request: ArxivFetchInput) -> SourceArtifact:
        await asyncio.sleep(0.01)
        
        if request.arxiv_id == "trigger_timeout":
            raise ArxivTimeoutError()
            
        return SourceArtifact(
            source_id=f"src_{uuid.uuid4().hex[:8]}",
            arxiv_id=request.arxiv_id,
            revision=request.revision or "v1",
            pdf_ref=f"s3://private-bucket/arxiv/{request.arxiv_id}.pdf",
            source_hash="sha256:dummyhash",
            metadata_ref=f"s3://private-bucket/arxiv/{request.arxiv_id}.json",
            fetched_at=datetime.now(timezone.utc)
        )
