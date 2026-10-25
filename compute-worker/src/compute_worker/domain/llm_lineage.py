"""Model lineage netral provider dan repositori status untuk pemanggilan LLM."""

from __future__ import annotations

import enum
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from typing import Mapping, Optional, Protocol
from uuid import UUID


class LlmCallStatus(str, enum.Enum):
    """Status siklus hidup pemanggilan LLM pada jejak lineage."""
    REQUESTED = "REQUESTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"
    RECONCILED = "RECONCILED"


class ValidationStatus(str, enum.Enum):
    """Status validasi keluaran pada jejak lineage pemanggilan LLM."""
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
    """Metadata satu attempt provider yang hanya menyimpan hash dan referensi privat tanpa konten prompt atau respons."""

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
        """Memvalidasi field dan invariant LlmCallLineageRecord setelah objek dibentuk."""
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
        """Menginisialisasi koleksi dan state internal InMemoryLlmCallLogRepository untuk satu instance."""
        self.records: dict[UUID, LlmCallLineageRecord] = {}

    def create(self, record: LlmCallLineageRecord) -> None:
        """Menyimpan catatan pemanggilan LLM baru di memori dengan status REQUESTED."""
        if record.status is not LlmCallStatus.REQUESTED:
            raise LlmCallLineageError("new call records must start as REQUESTED")
        if record.call_id in self.records:
            raise LlmCallLineageError("call_id already exists")
        self.records[record.call_id] = record

    def get(self, call_id: UUID) -> Optional[LlmCallLineageRecord]:
        """Mengambil catatan pemanggilan LLM berdasarkan id dari memori."""
        return self.records.get(call_id)

    def replace(self, record: LlmCallLineageRecord) -> None:
        """Memperbarui catatan pemanggilan LLM di memori sesuai transisi status yang sah."""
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


class FilesystemLlmCallLogRepository:
    """Repository lineage privat pada filesystem yang menyimpan metadata tersensor tanpa payload LLM mentah."""

    def __init__(self, root: str | os.PathLike[str]) -> None:
        """Mengikat root untuk operasi FilesystemLlmCallLogRepository."""
        self._root = Path(root).resolve()
        self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self._root, 0o700)

    @classmethod
    def from_environment(cls) -> "FilesystemLlmCallLogRepository":
        """Membangun repository lineage LLM dari konfigurasi environment."""
        return cls(os.getenv("LLM_LINEAGE_DIR", "/app/private-artifacts/llm-lineage"))

    def create(self, record: LlmCallLineageRecord) -> None:
        """Menyimpan catatan pemanggilan LLM baru ke filesystem dengan status REQUESTED."""
        if record.status is not LlmCallStatus.REQUESTED:
            raise LlmCallLineageError("new call records must start as REQUESTED")
        path = self._path(record.call_id)
        if path.exists():
            raise LlmCallLineageError("call_id already exists")
        self._write(path, self._encode(record))

    def get(self, call_id: UUID) -> Optional[LlmCallLineageRecord]:
        """Mengambil catatan pemanggilan LLM berdasarkan id dari filesystem."""
        path = self._path(call_id)
        if not path.is_file():
            return None
        try:
            return self._decode(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            raise LlmCallLineageError("lineage record is corrupt") from exc

    def replace(self, record: LlmCallLineageRecord) -> None:
        """Memperbarui catatan pemanggilan LLM sambil menegakkan transisi status yang sah."""
        previous = self.get(record.call_id)
        if previous is None:
            raise LlmCallLineageError("cannot replace an unknown call_id")
        if record.status is not previous.status:
            allowed = _ALLOWED_TRANSITIONS.get(previous.status, frozenset())
            if record.status not in allowed:
                raise LlmCallLineageError(
                    f"invalid call status transition: {previous.status.value} -> {record.status.value}"
                )
        self._write(self._path(record.call_id), self._encode(record))

    def _path(self, call_id: UUID) -> Path:
        """Menentukan lokasi record lineage privat dari identitas panggilan."""
        return self._root / f"{call_id}.json"

    @staticmethod
    def _encode(record: LlmCallLineageRecord) -> dict[str, object]:
        """Mengubah record lineage menjadi payload JSON yang dapat dipersistensikan."""
        return {
            "call_id": str(record.call_id),
            "parent_call_id": str(record.parent_call_id) if record.parent_call_id else None,
            "run_id": str(record.run_id),
            "job_id": str(record.job_id),
            "tenant_id": str(record.tenant_id),
            "user_id": str(record.user_id),
            "trace_id": str(record.trace_id),
            "span_id": str(record.span_id),
            "node_id": record.node_id,
            "attempt": record.attempt,
            "provider": record.provider,
            "model_version": record.model_version,
            "prompt_id": record.prompt_id,
            "prompt_version": record.prompt_version,
            "prompt_hash": record.prompt_hash,
            "input_schema_id": record.input_schema_id,
            "input_schema_version": record.input_schema_version,
            "output_schema_id": record.output_schema_id,
            "output_schema_version": record.output_schema_version,
            "input_hash": record.input_hash,
            "output_hash": record.output_hash,
            "status": record.status.value,
            "validation_status": record.validation_status.value,
            "validation_finding_codes": list(record.validation_finding_codes),
            "evidence_refs": list(record.evidence_refs),
            "started_at": record.started_at.isoformat(),
            "completed_at": record.completed_at.isoformat() if record.completed_at else None,
            "latency_ms": record.latency_ms,
            "input_tokens": record.input_tokens,
            "output_tokens": record.output_tokens,
            "cost_estimate": record.cost_estimate,
            "retry_number": record.retry_number,
            "error_category": record.error_category,
            "raw_payload_ref": record.raw_payload_ref,
            "redaction_version": record.redaction_version,
            "redacted_metadata": dict(record.redacted_metadata),
            "reconciled_status": record.reconciled_status.value if record.reconciled_status else None,
        }

    @staticmethod
    def _decode(value: dict[str, object]) -> LlmCallLineageRecord:
        """Memulihkan record lineage bertipe dari payload JSON tersimpan."""
        def dt(key: str) -> datetime:
            """Mengubah timestamp JSON opsional menjadi datetime untuk record lineage."""
            return datetime.fromisoformat(str(value[key]))

        reconciled = value.get("reconciled_status")
        return LlmCallLineageRecord(
            call_id=UUID(str(value["call_id"])),
            parent_call_id=UUID(str(value["parent_call_id"])) if value.get("parent_call_id") else None,
            run_id=UUID(str(value["run_id"])),
            job_id=UUID(str(value["job_id"])),
            tenant_id=UUID(str(value["tenant_id"])),
            user_id=UUID(str(value["user_id"])),
            trace_id=UUID(str(value["trace_id"])),
            span_id=UUID(str(value["span_id"])),
            node_id=str(value["node_id"]),
            attempt=int(value["attempt"]),
            provider=str(value["provider"]),
            model_version=str(value["model_version"]),
            prompt_id=str(value["prompt_id"]),
            prompt_version=str(value["prompt_version"]),
            prompt_hash=str(value["prompt_hash"]),
            input_schema_id=str(value["input_schema_id"]) if value.get("input_schema_id") else None,
            input_schema_version=str(value["input_schema_version"]) if value.get("input_schema_version") else None,
            output_schema_id=str(value["output_schema_id"]),
            output_schema_version=str(value["output_schema_version"]),
            input_hash=str(value["input_hash"]),
            output_hash=str(value["output_hash"]) if value.get("output_hash") else None,
            status=LlmCallStatus(str(value["status"])),
            validation_status=ValidationStatus(str(value["validation_status"])),
            validation_finding_codes=tuple(str(item) for item in value.get("validation_finding_codes", [])),
            evidence_refs=tuple(str(item) for item in value.get("evidence_refs", [])),
            started_at=dt("started_at"),
            completed_at=dt("completed_at") if value.get("completed_at") else None,
            latency_ms=int(value["latency_ms"]) if value.get("latency_ms") is not None else None,
            input_tokens=int(value["input_tokens"]) if value.get("input_tokens") is not None else None,
            output_tokens=int(value["output_tokens"]) if value.get("output_tokens") is not None else None,
            cost_estimate=float(value["cost_estimate"]) if value.get("cost_estimate") is not None else None,
            retry_number=int(value["retry_number"]),
            error_category=str(value["error_category"]) if value.get("error_category") else None,
            raw_payload_ref=str(value["raw_payload_ref"]) if value.get("raw_payload_ref") else None,
            redaction_version=str(value["redaction_version"]),
            redacted_metadata=value.get("redacted_metadata", {}),
            reconciled_status=LlmCallStatus(str(reconciled)) if reconciled else None,
        )

    @staticmethod
    def _write(path: Path, value: dict[str, object]) -> None:
        """Menulis record lineage privat ke penyimpanan filesystem secara atomik."""
        payload = json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")
        with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=".lineage-", delete=False) as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            temporary = Path(handle.name)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        os.chmod(path, 0o600)

def utc_now() -> datetime:
    """Return timezone-aware UTC time for lineage timestamps."""
    return datetime.now(tz=timezone.utc)


__all__ = [
    "FilesystemLlmCallLogRepository",
    "InMemoryLlmCallLogRepository",
    "LlmCallLineageError",
    "LlmCallLineageRecord",
    "LlmCallLogRepository",
    "LlmCallStatus",
    "ValidationStatus",
    "utc_now",
]
