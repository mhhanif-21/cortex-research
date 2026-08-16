"""
domain/report_checkpoint.py
============================
Checkpoint state model dan storage port untuk ReportOrchestrator.

Checkpoint adalah snapshot immutable dari state sebuah `report_run` yang
disimpan di object storage. `job_queue.payload_ref` menunjuk ke checkpoint
aktif sehingga Worker baru dapat me-resume run yang terputus tanpa
mengulang side effect yang sudah selesai.

Desain mengikuti AID-002 visibility protocol (2-step: tulis object →
conditional pointer update) dan hanya menyimpan pointer/hash di DB,
bukan full payload inline.

Referensi:
- AID-002   : canonical checkpoint envelope, visibility protocol, hash validation
- AID-001   : checkpoint dibuat setelah node 0a, 0b, 1, 2a, 2b, 2c, 3, setiap siklus 4/4b
- IC-JOB-001: payload_ref di job_queue menunjuk ke checkpoint aktif
- FR-GEN-004: setiap LLM call harus tertaut ke run_id (lewat checkpoint)
"""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID

from compute_worker.domain.report_run import ReportBudget, ReportRunStatus


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Versi schema checkpoint ini. Wajib disertakan di setiap checkpoint agar
# Worker bisa validasi kompatibilitas sebelum me-resume (AID-002 §8).
CHECKPOINT_SCHEMA_VERSION = "1.0"

# Prefix yang dipakai pada payload_ref untuk membedakan backend storage.
# "memory://" dipakai oleh InMemoryCheckpointStore (untuk test dan dev).
# "gs://" atau "s3://" akan digunakan saat real object storage tersedia.
MEMORY_STORE_PREFIX = "memory://"


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class CheckpointCorruptError(Exception):
    """
    Dilempar saat hash checkpoint tidak cocok dengan payload yang dimuat.

    Alasan business (AID-002 §2.1):
    Jika pointer menunjuk ke object yang hash/metadata-nya tidak cocok,
    job masuk kondisi CHECKPOINT_CORRUPT dan tidak boleh melanjutkan
    secara spekulatif — karena melanjutkan dari state yang corrupt bisa
    menyebabkan duplicate side effect atau laporan yang salah.
    """


class CheckpointMissingError(Exception):
    """Raised when an active checkpoint reference cannot be resolved.

    A missing pointer is not equivalent to a fresh run. Treating it as fresh
    could repeat provider calls or other side effects after storage loss.
    """


class CheckpointVersionMismatchError(Exception):
    """
    Dilempar saat versi schema checkpoint tidak kompatibel.

    Worker hanya boleh me-resume checkpoint yang memiliki migration function
    dan compatibility test tersedia (AID-002 §8: schema evolution).
    """


# ---------------------------------------------------------------------------
# Checkpoint model
# ---------------------------------------------------------------------------

@dataclass
class ReportRunState:
    """
    Snapshot state lengkap dari sebuah ReportRun pada titik checkpoint tertentu.

    Ini adalah model yang di-serialize ke JSON dan disimpan di object storage.
    Tidak menyimpan: API key, secret, full prompt, raw chain-of-thought,
    atau full paper text yang sudah tersedia sebagai source artifact (AID-002 §3).

    Fields:
        state_schema_version : Versi schema untuk evolusi (AID-002 §8).
        run_id               : UUID run yang sedang di-checkpoint.
        job_id               : UUID job di job_queue yang memiliki run ini.
        tenant_id            : Scope tenant untuk RLS (AID-002 §8).
        user_id              : User owner run.
        paper_revision_id    : Canonical paper ID ("arxiv:{id}{rev}") — business key.
        current_node         : Node/tahap terakhir yang berhasil diselesaikan.
        next_node            : Node pertama yang akan dieksekusi saat resume.
        lifecycle_status     : Status lifecycle run saat checkpoint dibuat.
        attempt              : Nomor attempt (mirror dari job.attempt_count).
        checkpoint_seq       : Sequence number checkpoint (inkrement setiap save).
        checkpoint_hash      : SHA-256 dari serialized state (dipakai validasi).
        budget               : Budget LLM call saat checkpoint disimpan.
        created_at           : Waktu run pertama kali dibuat.
        updated_at           : Waktu checkpoint ini disimpan.
        parent_run_id        : UUID run sebelumnya jika ini re-drive (opsional).
    """

    state_schema_version: str
    run_id: UUID
    job_id: UUID
    tenant_id: UUID
    user_id: UUID
    paper_revision_id: str
    current_node: str
    next_node: Optional[str]
    lifecycle_status: ReportRunStatus
    attempt: int
    checkpoint_seq: int
    checkpoint_hash: str
    budget_hard_call_cap: int
    budget_llm_calls_actual: int
    budget_repair_remaining: int
    budget_deadline_at: datetime
    created_at: datetime
    updated_at: datetime
    parent_run_id: Optional[UUID] = None

    # T09 control metadata. These fields are optional for compatibility with
    # the S5 baseline checkpoints; new durable checkpoints populate them.
    source_ref: Optional[str] = None
    input_ref: Optional[str] = None
    output_ref: Optional[str] = None
    input_hash: Optional[str] = None
    output_hash: Optional[str] = None
    prompt_id: Optional[str] = None
    prompt_version: Optional[str] = None
    prompt_hash: Optional[str] = None
    schema_id: Optional[str] = None
    schema_version: Optional[str] = None
    model_version: Optional[str] = None
    validation_status: Optional[str] = None
    validation_finding_codes: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    call_ids: tuple[UUID, ...] = ()
    parent_call_id: Optional[UUID] = None
    rerun_from_state: Optional[str] = None

    # ------------------------------------------------------------------
    # Serialization helpers
    # ------------------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        """
        Konversi ke dictionary yang aman untuk JSON serialization.

        UUID dan datetime dikonversi ke string agar JSON serializable.
        Field `checkpoint_hash` TIDAK disertakan dalam hash computation
        (hash dihitung dari semua field lain).
        """
        return {
            "state_schema_version": self.state_schema_version,
            "run_id": str(self.run_id),
            "job_id": str(self.job_id),
            "tenant_id": str(self.tenant_id),
            "user_id": str(self.user_id),
            "paper_revision_id": self.paper_revision_id,
            "current_node": self.current_node,
            "next_node": self.next_node,
            "lifecycle_status": self.lifecycle_status.value,
            "attempt": self.attempt,
            "checkpoint_seq": self.checkpoint_seq,
            "budget_hard_call_cap": self.budget_hard_call_cap,
            "budget_llm_calls_actual": self.budget_llm_calls_actual,
            "budget_repair_remaining": self.budget_repair_remaining,
            "budget_deadline_at": self.budget_deadline_at.isoformat(),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "parent_run_id": str(self.parent_run_id) if self.parent_run_id else None,
            "source_ref": self.source_ref,
            "input_ref": self.input_ref,
            "output_ref": self.output_ref,
            "input_hash": self.input_hash,
            "output_hash": self.output_hash,
            "prompt_id": self.prompt_id,
            "prompt_version": self.prompt_version,
            "prompt_hash": self.prompt_hash,
            "schema_id": self.schema_id,
            "schema_version": self.schema_version,
            "model_version": self.model_version,
            "validation_status": self.validation_status,
            "validation_finding_codes": list(self.validation_finding_codes),
            "evidence_refs": list(self.evidence_refs),
            "call_ids": [str(call_id) for call_id in self.call_ids],
            "parent_call_id": str(self.parent_call_id) if self.parent_call_id else None,
            "rerun_from_state": self.rerun_from_state,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ReportRunState":
        """
        Buat ReportRunState dari dictionary (hasil JSON deserialization).

        Args:
            data: Dictionary dengan keys sesuai to_dict().

        Raises:
            CheckpointVersionMismatchError: jika state_schema_version tidak kompatibel.
            KeyError/ValueError: jika field wajib hilang atau tipe tidak valid.
        """
        version = data.get("state_schema_version")
        if version != CHECKPOINT_SCHEMA_VERSION:
            raise CheckpointVersionMismatchError(
                f"Versi schema checkpoint tidak kompatibel: "
                f"dimuat={version!r}, didukung={CHECKPOINT_SCHEMA_VERSION!r}. "
                "Worker hanya bisa me-resume checkpoint yang kompatibel (AID-002 §8)."
            )
        return cls(
            state_schema_version=data["state_schema_version"],
            run_id=UUID(data["run_id"]),
            job_id=UUID(data["job_id"]),
            tenant_id=UUID(data["tenant_id"]),
            user_id=UUID(data["user_id"]),
            paper_revision_id=data["paper_revision_id"],
            current_node=data["current_node"],
            next_node=data.get("next_node"),
            lifecycle_status=ReportRunStatus(data["lifecycle_status"]),
            attempt=data["attempt"],
            checkpoint_seq=data["checkpoint_seq"],
            checkpoint_hash=data["checkpoint_hash"],
            budget_hard_call_cap=data["budget_hard_call_cap"],
            budget_llm_calls_actual=data["budget_llm_calls_actual"],
            budget_repair_remaining=data["budget_repair_remaining"],
            budget_deadline_at=datetime.fromisoformat(data["budget_deadline_at"]),
            created_at=datetime.fromisoformat(data["created_at"]),
            updated_at=datetime.fromisoformat(data["updated_at"]),
            parent_run_id=UUID(data["parent_run_id"]) if data.get("parent_run_id") else None,
            source_ref=data.get("source_ref"),
            input_ref=data.get("input_ref"),
            output_ref=data.get("output_ref"),
            input_hash=data.get("input_hash"),
            output_hash=data.get("output_hash"),
            prompt_id=data.get("prompt_id"),
            prompt_version=data.get("prompt_version"),
            prompt_hash=data.get("prompt_hash"),
            schema_id=data.get("schema_id"),
            schema_version=data.get("schema_version"),
            model_version=data.get("model_version"),
            validation_status=data.get("validation_status"),
            validation_finding_codes=tuple(str(item) for item in data.get("validation_finding_codes", [])),
            evidence_refs=tuple(str(item) for item in data.get("evidence_refs", [])),
            call_ids=tuple(UUID(str(item)) for item in data.get("call_ids", [])),
            parent_call_id=UUID(data["parent_call_id"]) if data.get("parent_call_id") else None,
            rerun_from_state=data.get("rerun_from_state"),
        )

    # ------------------------------------------------------------------
    # Hash computation
    # ------------------------------------------------------------------

    @classmethod
    def compute_hash(cls, state_dict: Dict[str, Any]) -> str:
        """
        Hitung SHA-256 hash dari state dictionary.

        Hash dihitung dari semua field KECUALI `checkpoint_hash` itu sendiri
        (untuk menghindari circular reference).

        Menggunakan `sort_keys=True` agar output JSON deterministik
        terlepas dari insert order dict di Python versi manapun.

        Args:
            state_dict: Dictionary dari to_dict() tanpa field checkpoint_hash.

        Returns:
            String hex SHA-256, format "sha256:{hex}".
        """
        # Kecualikan hash field sendiri dari komputasi
        payload = {k: v for k, v in state_dict.items() if k != "checkpoint_hash"}
        serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        return f"sha256:{digest}"

    def compute_own_hash(self) -> str:
        """Hitung hash dari state ini sendiri (convenience method)."""
        return self.compute_hash(self.to_dict())

    def is_hash_valid(self) -> bool:
        """
        True jika self.checkpoint_hash cocok dengan hash yang dihitung ulang.

        Dipakai oleh Worker saat load checkpoint untuk mendeteksi korupsi
        atau tampering (AID-002 §2.1: "hash/metadata-nya tidak cocok").
        """
        return self.checkpoint_hash == self.compute_own_hash()


# ---------------------------------------------------------------------------
# Storage port (abstract boundary)
# ---------------------------------------------------------------------------

class CheckpointStore(ABC):
    """
    Port abstrak untuk operasi checkpoint ke object storage.

    Implementasi konkret akan menggunakan GCS/S3/MinIO untuk production.
    InMemoryCheckpointStore digunakan untuk test dan local development.

    Mengikuti pola port/adapter (DP-002) agar ReportJobHandler tidak
    bergantung langsung ke implementasi storage tertentu.

    Referensi: AID-002 §2 (storage layout dan visibility protocol)
    """

    @abstractmethod
    async def save(self, state: ReportRunState) -> str:
        """
        Simpan checkpoint state ke object storage dan kembalikan payload_ref.

        Implementasi WAJIB:
        1. Serialize state ke JSON.
        2. Tulis object immutable ke storage.
        3. Kembalikan payload_ref yang bisa digunakan untuk load().

        payload_ref ini akan disimpan di job_queue.payload_ref oleh Worker
        setelah conditional pointer update (AID-002 §2.1).

        Args:
            state: State yang sudah terisi checkpoint_hash.

        Returns:
            Opaque payload_ref string (format bergantung implementasi).
        """

    @abstractmethod
    async def load(self, payload_ref: str) -> Optional[ReportRunState]:
        """
        Muat checkpoint dari payload_ref.

        Args:
            payload_ref: Ref yang sebelumnya dikembalikan oleh save().

        Returns:
            ReportRunState jika ditemukan, None jika ref tidak ada.

        Raises:
            CheckpointVersionMismatchError: jika schema version tidak kompatibel.
            CheckpointMissingError: jika ref aktif tidak ada; caller tidak boleh fresh-run.
        """


# ---------------------------------------------------------------------------
# In-memory implementasi (untuk test dan dev)
# ---------------------------------------------------------------------------

class InMemoryCheckpointStore(CheckpointStore):
    """
    Implementasi CheckpointStore yang menyimpan data di memori (dict).

    Digunakan untuk:
    - Unit test (tidak butuh infrastruktur external)
    - Local development sebelum object storage tersedia

    TIDAK untuk production: data hilang saat process restart.

    payload_ref format: "memory://{run_id}/{checkpoint_seq}"
    """

    def __init__(self) -> None:
        # Kunci: payload_ref string → value: serialized state dict
        # Menggunakan dict sederhana; di production pakai asyncio.Lock untuk thread safety
        self._store: Dict[str, Dict[str, Any]] = {}

    async def save(self, state: ReportRunState) -> str:
        """
        Simpan state ke in-memory store.

        Setiap checkpoint mendapat ref unik berdasarkan run_id + checkpoint_seq
        sehingga checkpoint lama tidak tertimpa (immutability per AID-002).

        Args:
            state: State yang akan disimpan. Harus sudah punya checkpoint_hash.

        Returns:
            payload_ref dalam format "memory://{run_id}/{checkpoint_seq}".
        """
        payload_ref = f"{MEMORY_STORE_PREFIX}{state.run_id}/{state.checkpoint_seq}"
        self._store[payload_ref] = state.to_dict()
        # Simpan kembali checkpoint_hash di store agar load() bisa ambil
        self._store[payload_ref]["checkpoint_hash"] = state.checkpoint_hash
        return payload_ref

    async def load(self, payload_ref: str) -> Optional[ReportRunState]:
        """
        Muat state dari in-memory store berdasarkan payload_ref.

        Args:
            payload_ref: Ref dari save().

        Returns:
            ReportRunState jika ditemukan, None jika tidak ada.

        Raises:
            CheckpointVersionMismatchError: jika schema version tidak kompatibel.
        """
        data = self._store.get(payload_ref)
        if data is None:
            return None
        return ReportRunState.from_dict(data)
