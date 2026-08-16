"""Typed presentation-translation models for the S5A-T04 owner path.

The English abstract remains immutable and canonical.  Translation fields are
presentation-only metadata and may degrade without blocking the paper flow.
References: FR-TRN-001..008, IC-TRANS-001, and LLD-007.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from compute_worker.domain.arxiv import RawCandidate


TranslationStatus = Literal[
    "azure_translate",
    "translation_pending",
    "translation_unavailable",
]


class TranslationError(Exception):
    """Base error for bounded Azure Translator failures."""

    def __init__(self, message: str, *, retryable: bool, category: str) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.category = category


class TranslationTimeoutError(TranslationError):
    """Azure request exceeded the approved timeout and may be retried once."""

    def __init__(self, message: str = "Azure Translator request timed out") -> None:
        super().__init__(message, retryable=True, category="timeout")


class TranslationUpstreamError(TranslationError):
    """Azure returned a bounded transient upstream failure."""

    def __init__(self, message: str = "Azure Translator upstream failure") -> None:
        super().__init__(message, retryable=True, category="upstream_error")


class TranslationQuotaError(TranslationError):
    """Azure quota/rate or local cost guard prevents another provider call."""

    def __init__(self, message: str = "Azure Translator quota or cost guard blocked the call") -> None:
        super().__init__(message, retryable=False, category="quota_or_cost_guard")


class TranslationCredentialError(TranslationError):
    """Azure credentials are invalid; retries would create a retry storm."""

    def __init__(self, message: str = "Azure Translator credentials are invalid") -> None:
        super().__init__(message, retryable=False, category="credential_error")


class TranslationMalformedDataError(TranslationError):
    """Azure response shape or item content failed contract validation."""

    def __init__(self, message: str = "Azure Translator returned malformed data") -> None:
        super().__init__(message, retryable=False, category="malformed_response")


class TranslationBatchItem(BaseModel):
    """One immutable paper plus its presentation translation state."""

    model_config = ConfigDict(frozen=True)

    arxiv_id: str
    revision: str
    title: str
    abstract_en: str
    source_url: str
    authors: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    source_hash: str
    abstract_id: str | None = None
    status: TranslationStatus = "translation_pending"
    character_count: int = 0
    error_category: str | None = None


class TranslationBatchResult(BaseModel):
    """Redacted batch evidence and translated presentation items."""

    model_config = ConfigDict(frozen=True)

    items: list[TranslationBatchItem]
    source_language: Literal["en"] = "en"
    target_language: Literal["id"] = "id"
    translator_version: str
    request_count: int
    retry_count: int
    total_character_count: int
    raw_payload_printed: bool = False
    secret_values_printed: bool = False

    @property
    def translated_count(self) -> int:
        """Return the number of items with a valid Indonesian translation."""

        return sum(item.status == "azure_translate" for item in self.items)

    @property
    def unavailable_count(self) -> int:
        """Return the number of items shown with English degraded fallback."""

        return sum(item.status == "translation_unavailable" for item in self.items)


class TranslationProviderPort(ABC):
    """Stable async boundary for Azure presentation translation."""

    @abstractmethod
    async def translate_batch(self, items: list[TranslationBatchItem]) -> TranslationBatchResult:
        """Translate a bounded batch without mutating the English source."""


def translation_item_from_candidate(candidate: RawCandidate) -> TranslationBatchItem:
    """Convert a real Arxiv candidate into a hash-keyed translation item."""

    return TranslationBatchItem(
        arxiv_id=candidate.arxiv_id,
        revision=candidate.revision,
        title=candidate.title,
        abstract_en=candidate.abstract,
        source_url=candidate.source_url,
        authors=list(candidate.authors),
        categories=list(candidate.categories),
        source_hash=sha256(candidate.abstract.encode("utf-8")).hexdigest(),
    )


def degraded_translation_result(
    items: list[TranslationBatchItem],
    *,
    category: str,
    status: TranslationStatus,
    translator_version: str = "azure-translator-v1",
) -> TranslationBatchResult:
    """Build a redacted English fallback after a bounded provider failure.

    The canonical English abstract is preserved and no provider payload or
    credential is introduced into the owner-facing result.
    """

    degraded_items = [
        item.model_copy(
            update={
                "abstract_id": None,
                "status": status,
                "character_count": len(item.abstract_en),
                "error_category": category,
            }
        )
        for item in items
    ]
    return TranslationBatchResult(
        items=degraded_items,
        translator_version=translator_version,
        request_count=0,
        retry_count=0,
        total_character_count=sum(len(item.abstract_en) for item in items),
    )
