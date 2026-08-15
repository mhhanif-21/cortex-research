from datetime import datetime
from typing import List, Optional, Literal
from pydantic import BaseModel, ConfigDict, Field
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
    # T02 policy fields are optional for backward compatibility with the
    # existing adapter contract. T03 will use them when the live adapter is
    # connected to Arxiv's REST query surface.
    query: str = ""
    category_key: str = ""
    arxiv_category: str = ""
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    sort_by: Literal["submittedDate"] = "submittedDate"
    sort_order: Literal["ascending", "descending"] = "descending"

class RawCandidate(BaseModel):
    model_config = ConfigDict(frozen=True)
    
    arxiv_id: str
    revision: str
    title: str
    abstract: str
    published_at: datetime
    source_url: str
    search_rank: int
    authors: List[str] = Field(default_factory=list)
    categories: List[str] = Field(default_factory=list)
    updated_at: Optional[datetime] = None
    pdf_url: Optional[str] = None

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
