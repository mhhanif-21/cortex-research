"""Tipe batas tervalidasi untuk generasi otonom inactivity satu hari."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InactivityCandidate(BaseModel):
    """A paper offered on the exact inactive local day and never triaged."""

    model_config = ConfigDict(frozen=True)

    paper_id: UUID
    paper_revision_id: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1, max_length=1024)
    abstract_en: str = Field(min_length=1)
    offered_rank: int = Field(ge=1)


class InactivitySelectionDecision(BaseModel):
    """One bounded, auditable decision; it is not hidden model reasoning."""

    model_config = ConfigDict(frozen=True)

    paper_id: UUID
    selected: bool
    rationale: str = Field(min_length=1, max_length=280)

    @field_validator("rationale")
    @classmethod
    def require_single_line_rationale(cls, value: str) -> str:
        """Menormalkan dan memvalidasi alasan keputusan menjadi satu baris tidak kosong."""
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("rationale must not be blank")
        return normalized


class InactivitySelectionOutput(BaseModel):
    """Provider output must decide every supplied candidate exactly once."""

    model_config = ConfigDict(frozen=True)

    decisions: tuple[InactivitySelectionDecision, ...]

    @field_validator("decisions")
    @classmethod
    def require_unique_papers(
        cls, value: tuple[InactivitySelectionDecision, ...]
    ) -> tuple[InactivitySelectionDecision, ...]:
        """Memvalidasi tidak ada id paper duplikat pada keputusan pemilihan."""
        identifiers = [item.paper_id for item in value]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("decisions must not contain duplicate paper IDs")
        return value


@dataclass(frozen=True)
class InactivitySelectionExecution:
    """Internal route evidence for model pre-ranking followed by Gemini final selection."""

    output: InactivitySelectionOutput
    final_selector_candidate_ids: frozenset[UUID]
    personalization_model_version: str | None


class InactivityRunResult(BaseModel):
    """Hasil eksekusi generasi inactivity beserta tanggal lokal dan jumlah terpilih."""
    model_config = ConfigDict(frozen=True)

    local_date: date
    selected_count: int = Field(ge=0, le=4)
    already_completed: bool = False
    in_progress: bool = False
