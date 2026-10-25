"""Model domain permintaan dan hasil akses arXiv."""

from datetime import datetime
from typing import List, Optional, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from abc import ABC, abstractmethod
from urllib.parse import urlsplit

# Error Taxonomy (from AID-003)

class ArxivError(Exception):
    """Base exception for Arxiv adapter errors."""
    def __init__(self, message: str, retryable: bool):
        """Menetapkan pesan dan metadata kegagalan ArxivError dari parameter konstruktor."""
        super().__init__(message)
        self.retryable = retryable

class ArxivTimeoutError(ArxivError):
    """Kesalahan timeout panggilan arXiv yang layak dicoba ulang."""

    def __init__(self, message: str = "Arxiv API request timed out"):
        """Menetapkan pesan dan metadata kegagalan ArxivTimeoutError dari parameter konstruktor."""
        super().__init__(message, retryable=True)

class ArxivRateLimitError(ArxivError):
    """Kesalahan pembatasan laju arXiv yang layak dicoba ulang."""

    def __init__(self, message: str = "Arxiv API rate limit exceeded"):
        """Menetapkan pesan dan metadata kegagalan ArxivRateLimitError dari parameter konstruktor."""
        super().__init__(message, retryable=True)

class ArxivUpstreamError(ArxivError):
    """Kesalahan 5xx dari hulu arXiv yang layak dicoba ulang."""

    def __init__(self, message: str = "Arxiv API upstream 5xx error"):
        """Menetapkan pesan dan metadata kegagalan ArxivUpstreamError dari parameter konstruktor."""
        super().__init__(message, retryable=True)

class ArxivMalformedDataError(ArxivError):
    """Kesalahan data arXiv cacat yang bersifat terminal."""

    def __init__(self, message: str = "Arxiv API returned malformed data"):
        """Menetapkan pesan dan metadata kegagalan ArxivMalformedDataError dari parameter konstruktor."""
        super().__init__(message, retryable=False) # Validation error, terminal

# DTOs

class SearchInput(BaseModel):
    """Permintaan pencarian arXiv beserta parameter halaman dan kategori."""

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
    """Kandidat paper mentah hasil pencarian arXiv sebelum normalisasi."""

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
    """Hasil pencarian arXiv berisi kandidat beserta hash kueri."""

    model_config = ConfigDict(frozen=True)
    
    candidates: List[RawCandidate]
    query_hash: str
    fetched_at: datetime

class ArxivFetchInput(BaseModel):
    """Permintaan pengambilan satu sumber arXiv beserta jenis kontennya."""

    model_config = ConfigDict(frozen=True)
    
    arxiv_id: str
    revision: Optional[str] = None
    expected_content: Literal["pdf", "metadata", "full_text"]

class SourceArtifact(BaseModel):
    """Artefak sumber arXiv tervalidasi beserta rujukan penyimpanan privat."""

    model_config = ConfigDict(frozen=True)
    
    source_id: str
    arxiv_id: str
    revision: str
    pdf_ref: Optional[str] = None
    source_hash: str
    source_hash_scope: Literal["pdf", "metadata"] = "pdf"
    metadata_ref: str
    fetched_at: datetime
    text_ref: Optional[str] = None
    text_hash: Optional[str] = None
    extraction_status: Literal["not_requested", "ready"] = "not_requested"
    extractor_version: Optional[str] = None
    artifact_version: str = "s5a-t06-v2"
    provenance_ref: Optional[str] = None
    report_ready: bool = False

    @field_validator("pdf_ref", "metadata_ref", "text_ref", "provenance_ref")
    @classmethod
    def private_uri_only(cls, value: Optional[str]) -> Optional[str]:
        """Menolak rujukan yang bukan URI penyimpanan privat."""

        if value is None:
            return None
        if urlsplit(value).scheme not in {"private", "s3", "gs"}:
            raise ValueError("source artifact references must be private URIs")
        return value

    @model_validator(mode="after")
    def ready_artifact_requires_text_reference(self) -> "SourceArtifact":
        """Menjamin konsistensi rujukan dan kesiapan artefak sumber."""

        if self.source_hash_scope == "metadata" and (
            self.pdf_ref or self.text_ref or self.report_ready
        ):
            raise ValueError("metadata-only source artifact cannot contain PDF/text readiness fields")
        if self.source_hash_scope == "pdf" and not self.pdf_ref:
            raise ValueError("PDF source artifact requires a private PDF reference")
        if self.report_ready and not self.text_ref:
            raise ValueError("report-ready source artifact requires a private text reference")
        if self.text_ref and not self.text_hash:
            raise ValueError("text reference requires a text hash")
        if self.extraction_status == "ready" and not self.extractor_version:
            raise ValueError("ready extraction requires an extractor version")
        return self

# Port (Interface)

class ArxivPort(ABC):
    """Port akses arXiv untuk pencarian kandidat dan pengambilan sumber."""

    @abstractmethod
    async def search_arxiv(self, request: SearchInput) -> SearchOutput:
        """Mencari kandidat arXiv dan melempar turunan ArxivError saat gagal."""

    @abstractmethod
    async def fetch_arxiv(self, request: ArxivFetchInput) -> SourceArtifact:
        """Mengambil satu artefak arXiv dan melempar turunan ArxivError saat gagal."""
