"""
service/report_job_handler.py
==============================
Implementasi ReportJobHandler — handler untuk job type "generate_report".

Handler ini merupakan entry point dari Worker untuk memulai atau me-resume
workflow multi-node generasi laporan. Pada S5-T02, node graph masih berupa
stub (placeholder). LLM call aktual diimplementasikan di S5-T03 ke atas.

Desain mengikuti pola port/adapter:
- Handler berinteraksi dengan CheckpointStore untuk resume/save state.
- Handler mengembalikan JobOutcome ke LeaseManager yang memperbarui job_queue.
- Tidak ada direct DB write dari handler — persistence atomik dilakukan di S5-T07.

Referensi:
- AID-002       : checkpoint visibility protocol, resume logic, corrupt detection
- AID-001 §5.3  : checkpoint dibuat setelah setiap node; side effect hanya di tahap 6
- AID-001 §6    : quality gate dan failure semantics
- IC-JOB-001    : job_queue source of truth, payload_ref pointer, retry policy
- FR-GEN-004    : hard cap 30 LLM call per attempt
- FR-GEN-010/011: retry policy — 4 jam, max 3x/hari
- BIZ-006       : atomic outcome Markdown + Signal JSON
- CLS-032/033   : ReportOrchestrator dan OutputValidator dari class-diagram_worker-ml-report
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

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Node constants
# ---------------------------------------------------------------------------

# Nama-nama node dalam graph report generation (AID-001, urutan eksekusi).
# S5-T02 hanya mendefinisikan stub; implementasi nyata di S5-T03+.
#
# Node 0a : Pre-flight — validasi job payload dan scope
# Node 0b : Extract — ambil teks paper dari Arxiv (FR-GEN-001)
# Node 1  : Plan — ekstrak problem statement (FR-GEN-002)
# Node 2a : Search — cari paper pembanding (FR-GEN-003)
# Node 2b : Filter — filter relevansi kandidat
# Node 2c : Tradeoff — ekstrak perbandingan tiap kandidat
# Node 3  : Write — tulis laporan Markdown Indonesia (FR-GEN-019)
# Node 4  : Evaluate — checklist validasi laporan
# Node 4b : Repair — perbaiki berdasarkan hasil checklist (max 3 repair cycle)
# Node 5  : Signal — generate signal JSON (BIZ-006)
# Node 6  : Persist — atomic persist Markdown + Signal (S5-T07, BIZ-006)

NODE_PREFLIGHT = "0a_preflight"
NODE_EXTRACT = "0b_extract"
NODE_PLAN = "1_plan"
NODE_SEARCH = "2a_search"
NODE_FILTER = "2b_filter"
NODE_TRADEOFF = "2c_tradeoff"
NODE_WRITE = "3_write"
NODE_EVALUATE = "4_evaluate"
NODE_REPAIR = "4b_repair"
NODE_SIGNAL = "5_signal"
NODE_PERSIST = "6_persist"

# Urutan node dalam linear stub graph (versi simplified untuk S5-T02).
# Fan-out paralel (2b/2c) dan repair cycle (4/4b) diimplementasikan di S5-T05+.
STUB_NODE_SEQUENCE = [
    NODE_PREFLIGHT,
    NODE_EXTRACT,
    NODE_PLAN,
    NODE_SEARCH,
    NODE_FILTER,
    NODE_TRADEOFF,
    NODE_WRITE,
    NODE_EVALUATE,
    NODE_SIGNAL,
    NODE_PERSIST,
]


# ---------------------------------------------------------------------------
# ReportJobHandler
# ---------------------------------------------------------------------------

class ReportJobHandler(JobHandler):
    """
    Handler untuk job type "generate_report" (IC-JOB-001).

    Tanggung jawab utama:
    1. Deteksi apakah job adalah fresh run atau resume dari checkpoint.
    2. Jika resume: load dan validasi checkpoint (hash, version, scope, lease).
    3. Jika corrupt: kembalikan outcome yang aman tanpa spekulatif restart.
    4. Jika fresh: inisialisasi ReportRun dan ReportRunState baru.
    5. Eksekusi node graph (stub di S5-T02, real di S5-T03+).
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
            job    : Job entity dari job_queue.
            context: JobContext dengan worker_id, correlation_id, deadline.

        Returns:
            JobOutcome.SUCCEEDED   — run selesai tanpa error.
            JobOutcome.RETRYABLE   — kegagalan sementara, akan di-retry.
            JobOutcome.FAILED      — kegagalan terminal, tidak akan di-retry.
        """
        now = datetime.now(tz=timezone.utc)

        try:
            # ----------------------------------------------------------------
            # Langkah 1: Deteksi fresh run vs resume
            # ----------------------------------------------------------------
            if job.payload_ref:
                # Ada checkpoint sebelumnya — coba resume
                run, state, outcome = await self._try_resume(job, context, now)
                if outcome is not None:
                    # Resume gagal atau run sudah terminal — kembalikan outcome
                    return outcome
            else:
                # Fresh run — inisialisasi ReportRun dan ReportRunState baru
                run, state = await self._initialize_fresh_run(job, context, now)

            # ----------------------------------------------------------------
            # Langkah 2: Jalankan node stub graph
            # ----------------------------------------------------------------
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

    # ------------------------------------------------------------------
    # Private: resume dari checkpoint
    # ------------------------------------------------------------------

    async def _try_resume(
        self,
        job: Job,
        context: JobContext,
        now: datetime,
    ) -> tuple[Optional[ReportRun], Optional[ReportRunState], Optional[JobOutcome]]:
        """
        Muat dan validasi checkpoint dari job.payload_ref.

        Alur validasi (AID-002 §2.1 visibility protocol):
        1. Load state dari payload_ref.
        2. Verifikasi schema version.
        3. Verifikasi hash (deteksi korupsi/tampering).
        4. Verifikasi scope (tenant_id, user_id, job_id cocok).
        5. Cek apakah state sudah terminal — jika ya, kembalikan outcome.

        Returns:
            Tuple (run, state, outcome):
            - Jika resume berhasil: (run, state, None) — caller lanjutkan graph.
            - Jika terminal: (None, None, JobOutcome.*) — caller return outcome ini.
            - Jika corrupt: (None, None, JobOutcome.RETRYABLE) — aman, tidak restart.

        Tidak melempar exception — semua error path mengembalikan outcome yang aman.
        """
        try:
            state = await self._store.load(job.payload_ref)
        except CheckpointMissingError:
            logger.error(
                "CHECKPOINT_MISSING: active checkpoint tidak ditemukan; graph tidak dijalankan",
                extra={"job_id": str(job.id)},
            )
            return None, None, JobOutcome.FAILED
        except CheckpointVersionMismatchError as exc:
            # Schema tidak kompatibel — tidak bisa resume, tapi bisa retry dari awal
            logger.warning(
                "Checkpoint schema version mismatch — tidak bisa resume",
                extra={"job_id": str(job.id), "payload_ref": job.payload_ref},
            )
            return None, None, JobOutcome.RETRYABLE
        except Exception as exc:
            logger.error(
                "Gagal load checkpoint",
                extra={"job_id": str(job.id), "payload_ref": job.payload_ref,
                       "error_type": type(exc).__name__},
            )
            return None, None, JobOutcome.RETRYABLE

        if state is None:
            # Semua store wajib fail-closed untuk missing refs. None tetap ditangani
            # untuk kompatibilitas fake lama agar tidak pernah menjadi fresh run.
            logger.warning(
                "CHECKPOINT_MISSING: checkpoint ref tidak ditemukan; graph tidak dijalankan",
                extra={"job_id": str(job.id), "payload_ref": job.payload_ref},
            )
            return None, None, JobOutcome.FAILED

        # ----------------------------------------------------------------
        # Validasi hash (AID-002 §2.1: pointer hash mismatch → CHECKPOINT_CORRUPT)
        # ----------------------------------------------------------------
        if not state.is_hash_valid():
            logger.error(
                "CHECKPOINT_CORRUPT: hash checkpoint tidak cocok — tidak melanjutkan secara spekulatif",
                extra={
                    "job_id": str(job.id),
                    "run_id": str(state.run_id),
                    "checkpoint_seq": state.checkpoint_seq,
                    "stored_hash": state.checkpoint_hash[:16] + "...",  # redact partial
                },
            )
            # Kembalikan RETRYABLE — LeaseManager akan schedule retry.
            # Tidak melempar exception agar LeaseManager bisa record error_reason.
            return None, None, JobOutcome.RETRYABLE

        # ----------------------------------------------------------------
        # Validasi scope (tenant_id, user_id, job_id harus cocok)
        # Ini penting untuk RLS — mencegah resume checkpoint milik job lain.
        # ----------------------------------------------------------------
        scope_ok = (
            state.job_id == job.id
            and state.tenant_id == job.tenant_id
            and state.user_id == job.user_id
        )
        if not scope_ok:
            logger.error(
                "CHECKPOINT_SCOPE_MISMATCH: scope checkpoint tidak cocok dengan job",
                extra={
                    "job_id": str(job.id),
                    "checkpoint_job_id": str(state.job_id),
                    # Tidak log tenant/user ID penuh — minimal redact
                },
            )
            return None, None, JobOutcome.RETRYABLE

        # ----------------------------------------------------------------
        # Cek apakah state sudah terminal (AID-002: terminal state immutable)
        # ----------------------------------------------------------------
        terminal_status = ReportRunStatus(state.lifecycle_status)
        if terminal_status in (
            ReportRunStatus.SUCCEEDED,
            ReportRunStatus.FAILED_TERMINAL,
            ReportRunStatus.CANCELLED,
        ):
            logger.info(
                "Checkpoint sudah dalam status terminal — tidak ada aksi",
                extra={
                    "job_id": str(job.id),
                    "run_id": str(state.run_id),
                    "status": str(terminal_status),
                },
            )
            if terminal_status == ReportRunStatus.SUCCEEDED:
                return None, None, JobOutcome.SUCCEEDED
            elif terminal_status == ReportRunStatus.CANCELLED:
                return None, None, JobOutcome.FAILED
            else:  # FAILED_TERMINAL
                return None, None, JobOutcome.FAILED

        # ----------------------------------------------------------------
        # Resume berhasil — rekonstruksi ReportRun dari state
        # ----------------------------------------------------------------
        from compute_worker.domain.report_run import ReportBudget
        budget = ReportBudget(
            hard_call_cap=state.budget_hard_call_cap,
            llm_calls_actual=state.budget_llm_calls_actual,
            repair_remaining=state.budget_repair_remaining,
            deadline_at=state.budget_deadline_at,
        )
        run = ReportRun(
            run_id=state.run_id,
            job_id=state.job_id,
            tenant_id=state.tenant_id,
            user_id=state.user_id,
            paper_revision_id=state.paper_revision_id,
            status=terminal_status,
            attempt=state.attempt,
            budget=budget,
            created_at=state.created_at,
            updated_at=now,
            parent_run_id=state.parent_run_id,
        )
        logger.info(
            "Resume dari checkpoint berhasil",
            extra={
                "job_id": str(job.id),
                "run_id": str(run.run_id),
                "resume_from_node": state.next_node,
                "checkpoint_seq": state.checkpoint_seq,
            },
        )
        return run, state, None

    # ------------------------------------------------------------------
    # Private: inisialisasi fresh run
    # ------------------------------------------------------------------

    async def _initialize_fresh_run(
        self,
        job: Job,
        context: JobContext,
        now: datetime,
    ) -> tuple[ReportRun, ReportRunState]:
        """
        Inisialisasi ReportRun dan ReportRunState baru untuk job yang belum punya checkpoint.

        Membuat run_id baru, budget penuh, dan checkpoint awal di node 0a (preflight).
        Checkpoint ini disimpan ke store tapi pointer (payload_ref) baru diupdate
        oleh Worker setelah conditional update (AID-002 §2.1).

        Args:
            job    : Job entity dari job_queue.
            context: JobContext runtime.
            now    : Waktu saat ini.

        Returns:
            Tuple (ReportRun, ReportRunState) yang siap dieksekusi.
        """
        run = ReportRun.create(
            run_id=uuid.uuid4(),
            job_id=job.id,
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            paper_revision_id=job.business_key or f"job:{job.id}",
            attempt=job.attempt_count + 1,  # attempt dimulai dari 1
            started_at=now,
            parent_run_id=None,
        )

        state = self._build_state(run, current_node=NODE_PREFLIGHT, next_node=NODE_EXTRACT, seq=0)

        # Simpan checkpoint awal (seq=0 = preflight, belum ada side effect)
        payload_ref = await self._save_checkpoint(state)

        logger.info(
            "Fresh ReportRun diinisialisasi",
            extra={
                "job_id": str(job.id),
                "run_id": str(run.run_id),
                "attempt": run.attempt,
                "payload_ref": payload_ref,
            },
        )
        return run, state

    # ------------------------------------------------------------------
    # Private: eksekusi stub graph
    # ------------------------------------------------------------------

    async def _execute_stub_graph(
        self,
        run: ReportRun,
        state: ReportRunState,
        job: Job,
        context: JobContext,
        now: datetime,
    ) -> tuple[ReportRun, ReportRunState, JobOutcome]:
        """
        Jalankan node graph dalam mode stub (S5-T02 scope).

        Setiap node saat ini adalah placeholder yang:
        1. Log node yang sedang dieksekusi.
        2. Update current_node/next_node di state.
        3. Simpan checkpoint (AID-001 §5.3: checkpoint setelah setiap node).
        4. Kembalikan success.

        LLM call aktual diimplementasikan di S5-T03 (Plan), S5-T04 (Write),
        S5-T05 (Evaluate/Repair), S5-T06 (Signal), S5-T07 (Persist atomik).

        Args:
            run   : ReportRun entity dengan status ACTIVE.
            state : ReportRunState checkpoint awal.
            job   : Job entity.
            context: JobContext.
            now   : Waktu saat ini.

        Returns:
            Tuple (run, state, outcome) setelah semua node selesai.
        """
        # `current_node` adalah node terakhir yang sukses. Resume wajib dimulai
        # pada `next_node`; memulai dari current_node akan mengulang side effect.
        if state.current_node not in STUB_NODE_SEQUENCE:
            logger.error(
                "CHECKPOINT_UNKNOWN_NODE: current_node tidak dikenal",
                extra={"job_id": str(job.id)},
            )
            return run, state, JobOutcome.FAILED
        if state.next_node is None:
            if state.lifecycle_status == ReportRunStatus.SUCCEEDED:
                return run, state, JobOutcome.SUCCEEDED
            logger.error(
                "CHECKPOINT_UNKNOWN_NODE: active checkpoint tidak memiliki next_node",
                extra={"job_id": str(job.id)},
            )
            return run, state, JobOutcome.FAILED
        start_node = state.next_node
        nodes = STUB_NODE_SEQUENCE

        # Temukan index node resume
        try:
            start_idx = nodes.index(start_node)
        except ValueError:
            logger.error(
                "CHECKPOINT_UNKNOWN_NODE: next_node tidak dikenal",
                extra={"job_id": str(job.id)},
            )
            return run, state, JobOutcome.FAILED

        for i, node in enumerate(nodes[start_idx:], start=start_idx):
            next_node = nodes[i + 1] if i + 1 < len(nodes) else None

            logger.debug(
                "Menjalankan node (stub)",
                extra={
                    "job_id": str(job.id),
                    "run_id": str(run.run_id),
                    "node": node,
                    "next_node": next_node,
                },
            )

            # --- Stub node execution ---
            # Di S5-T03+, setiap node akan memanggil LLM atau service nyata.
            # Saat ini hanya update state dan simpan checkpoint.
            state = self._build_state(
                run=run,
                current_node=node,
                next_node=next_node,
                seq=state.checkpoint_seq + 1,
            )
            await self._save_checkpoint(state)

        # Semua node selesai — tandai run sukses (stub: tidak ada validasi nyata)
        run = run.mark_succeeded(now=now)
        state = self._build_state(
            run=run,
            current_node=NODE_PERSIST,
            next_node=None,
            seq=state.checkpoint_seq + 1,
        )
        await self._save_checkpoint(state)

        return run, state, JobOutcome.SUCCEEDED

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_state(
        self,
        run: ReportRun,
        current_node: str,
        next_node: Optional[str],
        seq: int,
    ) -> ReportRunState:
        """
        Buat ReportRunState dari ReportRun entity saat ini.

        Hash dihitung dari semua field SEBELUM disimpan (compute_own_hash).
        Memastikan checkpoint yang disimpan selalu valid hash-nya.
        """
        now = datetime.now(tz=timezone.utc)
        # Buat state tanpa hash dulu (hash dihitung dari content)
        state = ReportRunState(
            state_schema_version=CHECKPOINT_SCHEMA_VERSION,
            run_id=run.run_id,
            job_id=run.job_id,
            tenant_id=run.tenant_id,
            user_id=run.user_id,
            paper_revision_id=run.paper_revision_id,
            current_node=current_node,
            next_node=next_node,
            lifecycle_status=run.status,
            attempt=run.attempt,
            checkpoint_seq=seq,
            checkpoint_hash="",  # placeholder sebelum compute
            budget_hard_call_cap=run.budget.hard_call_cap,
            budget_llm_calls_actual=run.budget.llm_calls_actual,
            budget_repair_remaining=run.budget.repair_remaining,
            budget_deadline_at=run.budget.deadline_at,
            created_at=run.created_at,
            updated_at=now,
            parent_run_id=run.parent_run_id,
        )
        # Isi hash yang benar
        state.checkpoint_hash = state.compute_own_hash()
        return state

    async def _save_checkpoint(self, state: ReportRunState) -> str:
        """
        Simpan checkpoint ke store dan kembalikan payload_ref.

        Dalam production, payload_ref ini akan digunakan untuk conditional
        pointer update di job_queue (AID-002 §2.1 visibility protocol).
        Di S5-T02, kita hanya simpan ke store tanpa DB update (S5-T07).
        """
        payload_ref = await self._store.save(state)
        return payload_ref
