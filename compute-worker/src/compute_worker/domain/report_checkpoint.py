"""
domain/report_checkpoint.py
Checkpoint state model dan storage port untuk ReportOrchestrator.

Checkpoint adalah snapshot immutable dari state sebuah `report_run` yang
disimpan di object storage. `job_queue.payload_ref` menunjuk ke checkpoint
aktif sehingga Worker baru dapat me-resume run yang terputus tanpa
mengulang side effect yang sudah selesai.

Desain mengikuti AID-002 visibility protocol (2-step: tulis object →
conditional pointer update) dan hanya menyimpan pointer/hash di DB,
bukan full payload inline.

Referensi:
- AID-002: canonical checkpoint envelope, visibility protocol, hash validation
- AID-001: checkpoint dibuat setelah node 0a, 0b, 1, 2a, 2b, 2c, 3, setiap siklus 4/4b
- IC-JOB-001: payload_ref di job_queue menunjuk ke checkpoint aktif
- FR-GEN-004: setiap LLM call harus tertaut ke run_id (lewat checkpoint)
"""

from __future__ import annotations

from compute_worker.domain.report_checkpoint_constants import (
    CHECKPOINT_SCHEMA_VERSION,
    MEMORY_STORE_PREFIX,
)
from compute_worker.domain.report_checkpoint_errors import (
    CheckpointCorruptError,
    CheckpointMissingError,
    CheckpointVersionMismatchError,
)
from compute_worker.domain.report_checkpoint_state import ReportRunState
from compute_worker.domain.report_checkpoint_store import (
    CheckpointStore,
    InMemoryCheckpointStore,
)
from compute_worker.domain.report_run import ReportBudget, ReportRunStatus


__all__ = [
    "CHECKPOINT_SCHEMA_VERSION",
    "MEMORY_STORE_PREFIX",
    "CheckpointCorruptError",
    "CheckpointMissingError",
    "CheckpointStore",
    "CheckpointVersionMismatchError",
    "InMemoryCheckpointStore",
    "ReportRunState",
]
