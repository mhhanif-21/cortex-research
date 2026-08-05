from datetime import datetime
from typing import List, Optional, Literal
from pydantic import BaseModel, HttpUrl, ConfigDict
from abc import ABC, abstractmethod

# -------------------------------------------------------------------
# Error Taxonomy (from AID-003)
# -------------------------------------------------------------------

class ArxivError(Exception):
    """Base exception for Arxiv adapter errors."""
    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable

class ArxivTimeoutError(ArxivError):
    def __init__(self, message: str = "Arxiv API request timed out"):
        super().__init__(message, retryable=True)

class ArxivRateLimitError(ArxivError):
    def __init__(self, message: str = "Arxiv API rate limit exceeded"):
        super().__init__(message, retryable=True)

class ArxivUpstreamError(ArxivError):
    def __init__(self, message: str = "Arxiv API upstream 5xx error"):
        super().__init__(message, retryable=True)

class ArxivMalformedDataError(ArxivError):
    def __init__(self, message: str = "Arxiv API returned malformed data"):
        super().__init__(message, retryable=False) # Validation error, terminal

# -------------------------------------------------------------------
# DTOs
# -------------------------------------------------------------------

class SearchInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    
    keyword_variant: Literal["broad", "narrow"]
    keywords: List[str]
    page: int
    limit: int
    query_hash: str

class RawCandidate(BaseModel):
    model_config = ConfigDict(frozen=True)
    
    arxiv_id: str
    revision: str
    title: str
    abstract: str
    published_at: datetime
    source_url: str
    search_rank: int

class SearchOutput(BaseModel):
    model_config = ConfigDict(frozen=True)
    
    candidates: List[RawCandidate]
    query_hash: str
    fetched_at: datetime

class ArxivFetchInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    
    arxiv_id: str
    revision: Optional[str] = None
    expected_content: Literal["pdf", "metadata", "full_text"]

class SourceArtifact(BaseModel):
    model_config = ConfigDict(frozen=True)
    
    source_id: str
    arxiv_id: str
    revision: str
    pdf_ref: str
    source_hash: str
    metadata_ref: str
    fetched_at: datetime

# -------------------------------------------------------------------
# Port (Interface)
# -------------------------------------------------------------------

class ArxivPort(ABC):
    @abstractmethod
    async def search_arxiv(self, request: SearchInput) -> SearchOutput:
        """
        Search arxiv based on keywords. 
        Raises ArxivError subclasses on failure.
        """
        pass

    @abstractmethod
    async def fetch_arxiv(self, request: ArxivFetchInput) -> SourceArtifact:
        """
        Fetch specific arxiv artifact.
        Raises ArxivError subclasses on failure.
        """
        pass
