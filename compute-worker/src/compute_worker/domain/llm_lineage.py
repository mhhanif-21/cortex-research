"""Provider-neutral lineage model and status repository for LLM calls.

This module stores metadata needed to replay and audit a call without storing
the prompt, paper content, model response, secrets, or hidden reasoning.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Mapping, Optional, Protocol
from uuid import UUID


class LlmCallStatus(str, enum.Enum):
    REQUESTED = "REQUESTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"
    RECONCILED = "RECONCILED"


class ValidationStatus(str, enum.Enum):
    NOT_RUN = "not_run"
    PASSED = "passed"
    FAILED = "failed"
    PARTIAL = "partial"


_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_TERMINAL_CALL_STATUSES = frozenset({
    LlmCallStatus.SUCCEEDED,
    LlmCallStatus.FAILED,
    LlmCallStatus.RECONCILED,
})
_ALLOWED_TRANSITIONS = {
    LlmCallStatus.REQUESTED: frozenset({
        LlmCallStatus.SUCCEEDED,
        LlmCallStatus.FAILED,
        LlmCallStatus.UNKNOWN,
    }),
    LlmCallStatus.UNKNOWN: frozenset({LlmCallStatus.RECONCILED}),
}


class LlmCallLineageError(ValueError):
    """Raised when a lineage record or status transition is invalid."""


@dataclass(frozen=True)
class LlmCallLineageRecord:
    """Metadata record for exactly one provider-call attempt.

    `raw_payload_ref` is only a reference to separately governed encrypted
    storage. The normal record itself contains hashes and references, never
    prompt/response content. `reconciled_status` retains the known outcome of
    an original UNKNOWN call while preserving its historical status.
    """

    call_id: UUID
    run_id: UUID
    job_id: UUID
    tenant_id: UUID
    user_id: UUID
    trace_id: UUID
    span_id: UUID
    node_id: str
    attempt: int
    provider: str
    model_version: str
    prompt_id: str
    prompt_version: str
    prompt_hash: str
    input_schema_id: Optional[str]
    input_schema_version: Optional[str]
    output_schema_id: str
    output_schema_version: str
    input_hash: str
    output_hash: Optional[str]
    status: LlmCallStatus
    validation_status: ValidationStatus
    validation_finding_codes: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    started_at: datetime
    completed_at: Optional[datetime]
    latency_ms: Optional[int]
    input_tokens: Optional[int]
    output_tokens: Optional[int]
    cost_estimate: Optional[float]
    retry_number: int
    parent_call_id: Optional[UUID]
    error_category: Optional[str]
    raw_payload_ref: Optional[str]
    redaction_version: str
    redacted_metadata: Mapping[str, object] = field(default_factory=dict)
    reconciled_status: Optional[LlmCallStatus] = None

    def __post_init__(self) -> None:
        if self.attempt < 1:
            raise LlmCallLineageError("attempt must be >= 1")
        if self.retry_number < 0:
            raise LlmCallLineageError("retry_number must be >= 0")
        if self.latency_ms is not None and self.latency_ms < 0:
            raise LlmCallLineageError("latency_ms must be >= 0")
        for name, value in (
            ("prompt_hash", self.prompt_hash),
            ("input_hash", self.input_hash),
        ):
            if not _HASH_RE.fullmatch(value):
                raise LlmCallLineageError(f"{name} must be a sha256 hash")
        if self.output_hash is not None and not _HASH_RE.fullmatch(self.output_hash):
            raise LlmCallLineageError("output_hash must be a sha256 hash")
        if self.status is LlmCallStatus.RECONCILED and self.reconciled_status not in (
            LlmCallStatus.SUCCEEDED,
            LlmCallStatus.FAILED,
        ):
            raise LlmCallLineageError(
                "RECONCILED record must retain a SUCCEEDED or FAILED outcome"
            )

    @property
    def is_terminal(self) -> bool:
        """Whether this record cannot transition again."""
        return self.status in _TERMINAL_CALL_STATUSES


class LlmCallLogRepository(Protocol):
    """Persistence port for append-oriented lineage metadata."""

    def create(self, record: LlmCallLineageRecord) -> None:
        """Persist a new REQUESTED record."""

    def get(self, call_id: UUID) -> Optional[LlmCallLineageRecord]:
        """Load one record by call ID."""

    def replace(self, record: LlmCallLineageRecord) -> None:
        """Persist one validated status transition."""


class InMemoryLlmCallLogRepository:
    """Deterministic repository used by unit tests and local replay."""

    def __init__(self) -> None:
        self.records: dict[UUID, LlmCallLineageRecord] = {}

    def create(self, record: LlmCallLineageRecord) -> None:
        if record.status is not LlmCallStatus.REQUESTED:
            raise LlmCallLineageError("new call records must start as REQUESTED")
        if record.call_id in self.records:
            raise LlmCallLineageError("call_id already exists")
        self.records[record.call_id] = record

    def get(self, call_id: UUID) -> Optional[LlmCallLineageRecord]:
        return self.records.get(call_id)

    def replace(self, record: LlmCallLineageRecord) -> None:
        previous = self.records.get(record.call_id)
        if previous is None:
            raise LlmCallLineageError("cannot replace an unknown call_id")
        if record.status is not previous.status:
            allowed = _ALLOWED_TRANSITIONS.get(previous.status, frozenset())
            if record.status not in allowed:
                raise LlmCallLineageError(
                    f"invalid call status transition: {previous.status.value} -> {record.status.value}"
                )
        self.records[record.call_id] = record


def utc_now() -> datetime:
    """Return timezone-aware UTC time for lineage timestamps."""
    return datetime.now(tz=timezone.utc)


__all__ = [
    "InMemoryLlmCallLogRepository",
    "LlmCallLineageError",
    "LlmCallLineageRecord",
    "LlmCallLogRepository",
    "LlmCallStatus",
    "ValidationStatus",
    "utc_now",
]
