"""Kontrak respons publik bertipe untuk pemulihan percakapan Studio."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, Field


class StudioCommandResponse(BaseModel):
    """Menyajikan command tanpa payload provider maupun traceback internal."""

    id: UUID
    room_id: UUID
    kind: str
    status: str
    result: dict[str, Any] | None = None
    failure_code: str | None = None
    created_at: datetime
    updated_at: datetime


class StudioMessageResponse(BaseModel):
    """Menetapkan identitas stabil, waktu nullable dan artefak opsional pada pesan asisten."""

    id: UUID
    role: str
    text: str
    created_at: datetime | None = None
    request_id: UUID | None = None
    intent: str | None = None
    run_id: UUID | None = None
    status: str | None = None
    spec_version: int | None = None
    system_notice: bool = False
    artifact_type: Literal["format_draft", "example_report", "published_format"] | None = None
    specification_snapshot: dict[str, Any] | None = None
    updated_sections: list[str] = Field(default_factory=list)


class StudioExampleResponse(BaseModel):
    """Menyajikan metadata sumber tanpa mengekspor isi sumber privat."""

    reference: str
    title: str | None = None


class StudioRunResponse(BaseModel):
    """Membawa hasil preview publik dengan dokumen yang dapat dimuat terpisah."""

    id: UUID
    paper_id: str
    spec_version: int
    status: str
    failure: str | None = None
    quality_findings: list[Any] | None = None
    document: dict[str, Any] | None = None


class StudioRoomResponse(BaseModel):
    """Mendefinisikan snapshot client yang bebas checkpoint dan ledger provider."""

    id: UUID
    version: int
    spec_version: int
    state: str
    name: str | None = None
    active_run: UUID | None = None
    messages: list[StudioMessageResponse]
    examples: list[str]
    example_details: list[StudioExampleResponse]
    runs: list[StudioRunResponse]
    preview_run_ids: list[UUID] = Field(default_factory=list)
    specification: dict[str, Any] | None = None
    summary: dict[str, Any] | None = None
    published: dict[str, Any] | None = None
    active_command: StudioCommandResponse | None = None
    capabilities: dict[str, bool]
