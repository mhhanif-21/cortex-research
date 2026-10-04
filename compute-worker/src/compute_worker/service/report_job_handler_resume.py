"""Logika resume checkpoint dan inisialisasi fresh run untuk ReportJobHandler."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.report_checkpoint import (
    CheckpointMissingError,
    CheckpointVersionMismatchError,
    ReportRunState,
)
from compute_worker.domain.report_run import ReportRun, ReportRunStatus
from compute_worker.domain.router import JobContext
from compute_worker.service.report_job_handler_graph import (
    NODE_EXTRACT,
    NODE_PREFLIGHT,
    logger,
)


class ReportJobResumeMixin:
    """Menyediakan pemulihan checkpoint tervalidasi dan pembuatan run baru."""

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

        # Validasi hash (AID-002 §2.1: pointer hash mismatch → CHECKPOINT_CORRUPT)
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

        # Validasi scope (tenant_id, user_id, job_id harus cocok)
        # Ini penting untuk RLS — mencegah resume checkpoint milik job lain.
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

        # Cek apakah state sudah terminal (AID-002: terminal state immutable)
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

        # Resume berhasil — rekonstruksi ReportRun dari state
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

    # Private: inisialisasi fresh run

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
            job: Job entity dari job_queue.
            context: JobContext runtime.
            now: Waktu saat ini.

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
