"""Batas data bertipe untuk alur penemuan harian persisten."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DiscoveryTopicSlot(BaseModel):
    """Slot topik penemuan harian dengan urutan peringkatnya."""
    model_config = ConfigDict(frozen=True)

    id: UUID
    category_name: str
    category_key: str | None = None
    arxiv_category: str | None = None
    rank: int = Field(ge=1, le=10)
    fallback_pointer_month: date | None = None


class DiscoveryCandidate(BaseModel):
    """Kandidat paper hasil penemuan beserta slot topik dan skor relevansinya."""
    model_config = ConfigDict(frozen=True)

    id: UUID
    topic_slot_id: UUID
    topic_rank: int = Field(ge=1, le=10)
    search_mode: Literal["current_day", "fallback"]
    window_start: datetime
    window_end: datetime
    arxiv_id: str
    source_revision: str
    title: str
    authors: tuple[str, ...]
    abstract_en: str = Field(min_length=1)
    source_url: str
    published_at: datetime
    search_rank: int = Field(ge=1)

    @property
    def canonical_id(self) -> str:
        """Membangun identitas kanonik kandidat dari arxiv id dan revisi sumber."""
        return f"arxiv:{self.arxiv_id}{self.source_revision}"


class DailyRankingOutput(BaseModel):
    """The bounded response shape accepted from Gemini for one topic slot."""

    model_config = ConfigDict(frozen=True)

    ranked_candidate_ids: tuple[str, ...]

    @field_validator("ranked_candidate_ids")
    @classmethod
    def require_unique_ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        """Memvalidasi id kandidat hasil perankingan tidak mengandung duplikat."""
        if len(value) != len(set(value)):
            raise ValueError("ranked_candidate_ids must not contain duplicates")
        return value


class DailyDiscoveryResult(BaseModel):
    """Hasil eksekusi penemuan harian beserta tanggal lokal dan jumlah terpilih."""
    model_config = ConfigDict(frozen=True)

    local_date: date
    selected_count: int = Field(ge=0, le=10)
    already_completed: bool = False
