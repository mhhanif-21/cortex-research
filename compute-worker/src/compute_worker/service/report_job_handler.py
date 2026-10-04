"""
service/report_job_handler.py
Implementasi ReportJobHandler — handler untuk job type "generate_report".

Handler ini merupakan entry point dari Worker untuk memulai atau me-resume
workflow multi-node generasi laporan. Pada, node graph masih berupa
stub (placeholder). LLM call aktual diimplementasikan di ke atas.

Desain mengikuti pola port/adapter:
- Handler berinteraksi dengan CheckpointStore untuk resume/save state.
- Handler mengembalikan JobOutcome ke LeaseManager yang memperbarui job_queue.
- Tidak ada direct DB write dari handler — persistence atomik dilakukan di.

Referensi:
- AID-002: checkpoint visibility protocol, resume logic, corrupt detection
- AID-001 §5.3: checkpoint dibuat setelah setiap node; side effect hanya di tahap 6
- AID-001 §6: quality gate dan failure semantics
- IC-JOB-001: job_queue source of truth, payload_ref pointer, retry policy
- FR-GEN-004: hard cap 30 LLM call per attempt
- FR-GEN-010/011: retry policy — 4 jam, max 3x/hari
- BIZ-006: atomic outcome Markdown + Signal JSON
- CLS-032/033: ReportOrchestrator dan OutputValidator dari class-diagram_worker-ml-report
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.report_checkpoint import (
    CheckpointCorruptError,
    CheckpointMissingError,
    CheckpointStore,
    CheckpointVersionMismatchError,
    ReportRunState,
    CHECKPOINT_SCHEMA_VERSION,
)
from compute_worker.domain.report_run import (
    ReportRun,
    ReportRunStatus,
    InvalidStatusTransitionError,
)
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.service.report_job_handler_graph import (
    NODE_EVALUATE,
    NODE_EXTRACT,
    NODE_FILTER,
    NODE_PERSIST,
    NODE_PLAN,
    NODE_PREFLIGHT,
    NODE_REPAIR,
    NODE_SEARCH,
    NODE_SIGNAL,
    NODE_TRADEOFF,
    NODE_WRITE,
    STUB_NODE_SEQUENCE,
    ReportJobGraphMixin,
    logger,
)
from compute_worker.service.report_job_handler_resume import ReportJobResumeMixin


class ReportJobHandler(ReportJobResumeMixin, ReportJobGraphMixin):
    """
    Handler untuk job type "generate_report" (IC-JOB-001).

    Tanggung jawab utama:
    1. Deteksi apakah job adalah fresh run atau resume dari checkpoint.
    2. Jika resume: load dan validasi checkpoint (hash, version, scope, lease).
    3. Jika corrupt: kembalikan outcome yang aman tanpa spekulatif restart.
    4. Jika fresh: inisialisasi ReportRun dan ReportRunState baru.
    5. Eksekusi node graph (stub di, real di +).
    6. Simpan checkpoint setelah setiap node yang didefinisikan AID-001 §5.3.
    7. Kembalikan JobOutcome ke LeaseManager.

    Menggunakan CheckpointStore sebagai port — implementasi konkret
    diinjeksikan saat konstruksi (dependency injection via constructor).

    Args:
        checkpoint_store: Durable storage backend for checkpoints. The owner/runtime path must
            inject a durable store; the in-memory fake is test-only.
    """

    def __init__(
        self,
        checkpoint_store: Optional[CheckpointStore] = None,
    ) -> None:
        if checkpoint_store is None:
            raise ValueError(
                "durable checkpoint store is required; InMemoryCheckpointStore is test-only"
            )
        self._store = checkpoint_store

    async def handle(self, job: Job, context: JobContext) -> JobOutcome:
        """
        Entry point eksekusi job generate_report.

        Alur kerja:
        1. Cek job.payload_ref:
           - None → fresh run (TC-001)
           - Ada → coba resume dari checkpoint (TC-002, TC-003, TC-004)
        2. Validasi checkpoint jika ada.
        3. Jalankan node stub graph dari posisi resume atau dari awal.
        4. Simpan checkpoint di tiap node.
        5. Kembalikan outcome yang sesuai.

        Args:
            job: Job entity dari job_queue.
            context: JobContext dengan worker_id, correlation_id, deadline.

        Returns:
            JobOutcome.SUCCEEDED — run selesai tanpa error.
            JobOutcome.RETRYABLE — kegagalan sementara, akan di-retry.
            JobOutcome.FAILED — kegagalan terminal, tidak akan di-retry.
        """
        now = datetime.now(tz=timezone.utc)

        try:
            # Langkah 1: Deteksi fresh run vs resume
            if job.payload_ref:
                # Ada checkpoint sebelumnya — coba resume
                run, state, outcome = await self._try_resume(job, context, now)
                if outcome is not None:
                    # Resume gagal atau run sudah terminal — kembalikan outcome
                    return outcome
            else:
                # Fresh run — inisialisasi ReportRun dan ReportRunState baru
                run, state = await self._initialize_fresh_run(job, context, now)

            # Langkah 2: Jalankan node stub graph
            run, state, outcome = await self._execute_stub_graph(
                run, state, job, context, now
            )
            return outcome

        except Exception as exc:
            # Unexpected error — log dan kembalikan RETRYABLE agar job bisa di-retry
            # sesuai IC-JOB-001 retry policy (4 jam, max 3x/hari).
            # TIDAK menyimpan detail exception ke log karena bisa mengandung
            # konten sensitif dari paper (SA-004: redact PII/secret dari log).
            logger.error(
                "Unexpected error in ReportJobHandler",
                extra={
                    "job_id": str(job.id),
                    "job_type": job.type,
                    "error_type": type(exc).__name__,
                    # Tidak log exc.args karena bisa mengandung konten paper
                },
            )
            return JobOutcome.RETRYABLE
