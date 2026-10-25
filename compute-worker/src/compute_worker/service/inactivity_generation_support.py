"""Konstanta, protokol, dan validator seleksi inactivity."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from compute_worker.domain.inactivity_generation import (
    InactivityCandidate,
    InactivitySelectionDecision,
    InactivitySelectionExecution,
    InactivitySelectionOutput,
)
from compute_worker.domain.job import Job


JAKARTA = ZoneInfo("Asia/Jakarta")
RUNNING = "running"
FINAL_RUN_STATUSES = frozenset({"skipped", "empty", "selected", "notified"})
DEFAULT_RESEARCH_GOAL = "Memantau perkembangan Artificial Intelligence, Machine Learning, dan implementasinya."
HARD_MAX_SELECTED_PAPERS = 4
MAX_RATIONALE_LENGTH = 280
DEFAULT_RUN_STALE_AFTER = timedelta(minutes=30)


class InactivityGenerationStateError(RuntimeError):
    """A selection result is invalid for the durable inactivity state."""


class InactivitySelector(Protocol):
    """Antarmuka pemilihan paper untuk ringkasan inactivity."""
    async def select(
        self,
        *,
        job: Job,
        research_goal: str,
        signals: Sequence[Mapping[str, Any]],
        candidates: Sequence[InactivityCandidate],
        min_reports: int,
        max_reports: int,
    ) -> InactivitySelectionOutput | InactivitySelectionExecution:
        """Memilih himpunan paper untuk ringkasan inactivity berdasarkan sinyal."""
        ...


def _local_day_bounds(local_date: date) -> tuple[datetime, datetime]:
    """Menghitung batas UTC dari satu tanggal kalender pada zona waktu akun."""
    start = datetime.combine(local_date, time.min, tzinfo=JAKARTA).astimezone(timezone.utc)
    return start, (start + timedelta(days=1))


def _validated_quota(raw: Any) -> tuple[int, int]:
    """Memvalidasi kuota inactivity agar berada dalam batas konfigurasi yang diizinkan."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise InactivityGenerationStateError("generation quota JSON is invalid") from exc
    if raw is not None and not isinstance(raw, Mapping):
        raise InactivityGenerationStateError("generation quota must be an object")
    value = raw or {}
    minimum = value.get("min_reports", 1)
    maximum = value.get("max_reports", 4)
    if isinstance(minimum, bool) or isinstance(maximum, bool):
        raise InactivityGenerationStateError("generation quota must use integers")
    if (
        not isinstance(minimum, int)
        or not isinstance(maximum, int)
        or not 1 <= minimum <= maximum <= HARD_MAX_SELECTED_PAPERS
    ):
        raise InactivityGenerationStateError("generation quota must be within 1..4")
    return minimum, maximum


def _json_mapping(raw: Any, label: str) -> Mapping[str, Any]:
    """Mengurai nilai JSON menjadi pemetaan metadata yang dibutuhkan workflow inactivity."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise InactivityGenerationStateError(f"{label} JSON is invalid") from exc
    if not isinstance(raw, Mapping):
        raise InactivityGenerationStateError(f"{label} must be an object")
    return dict(raw)


def _validated_decisions(
    candidates: Sequence[InactivityCandidate], output: InactivitySelectionOutput, minimum: int, maximum: int
) -> tuple[InactivitySelectionDecision, ...]:
    """Memvalidasi keputusan seleksi inactivity terhadap kandidat yang tersedia."""
    by_id = {candidate.paper_id for candidate in candidates}
    decisions = output.decisions
    if {item.paper_id for item in decisions} != by_id or len(decisions) != len(candidates):
        raise InactivityGenerationStateError("Gemini must decide each untouched candidate exactly once")
    # Rationale wajib dibatasi sebelum insert agar tidak memicu retry tanpa akhir.
    for item in decisions:
        if not 1 <= len(item.rationale) <= MAX_RATIONALE_LENGTH:
            raise InactivityGenerationStateError("rationale must be between 1 and 280 characters")
    selected = sum(item.selected for item in decisions)
    if selected > HARD_MAX_SELECTED_PAPERS:
        raise InactivityGenerationStateError("inactivity selection exceeds the hard limit of four papers")
    lower_bound = min(minimum, len(candidates))
    if not lower_bound <= selected <= maximum:
        raise InactivityGenerationStateError("Gemini selection is outside the configured quota")
    return decisions


def _run_id_from_payload(payload_ref: str | None) -> UUID:
    """Mengambil UUID run dari payload job inactivity yang tervalidasi."""
    prefix = "postgres://inactivity-generation/"
    if not payload_ref or not payload_ref.startswith(prefix):
        raise InactivityGenerationStateError("summary job payload is invalid")
    try:
        return UUID(payload_ref.removeprefix(prefix))
    except ValueError as exc:
        raise InactivityGenerationStateError("summary job run identifier is invalid") from exc
