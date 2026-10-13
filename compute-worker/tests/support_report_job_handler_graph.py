"""Konstanta node dan eksekusi stub graph untuk ReportJobHandler."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.report_checkpoint import (
    ReportRunState,
    CHECKPOINT_SCHEMA_VERSION,
)
from compute_worker.domain.report_run import ReportRun, ReportRunStatus
from compute_worker.domain.router import JobContext


logger = logging.getLogger("compute_worker.service.report_job_handler")


# Node constants

# Nama-nama node dalam graph report generation (AID-001, urutan eksekusi).
# hanya mendefinisikan stub; implementasi nyata di +.
#
# Node 0a: Pre-flight — validasi job payload dan scope
# Node 0b: Extract — ambil teks paper dari Arxiv (FR-GEN-001)
# Node 1: Plan — ekstrak problem statement (FR-GEN-002)
# Node 2a: Search — cari paper pembanding (FR-GEN-003)
# Node 2b: Filter — filter relevansi kandidat
# Node 2c: Tradeoff — ekstrak perbandingan tiap kandidat
# Node 3: Write — tulis laporan Markdown Indonesia (FR-GEN-019)
# Node 4: Evaluate — checklist validasi laporan
# Node 4b: Repair — perbaiki berdasarkan hasil checklist (max 3 repair cycle)
# Node 5: Signal — generate signal JSON (BIZ-006)
# Node 6: Persist — atomic persist Markdown + Signal (, BIZ-006)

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

# Urutan node dalam linear stub graph (versi simplified untuk ).
# Fan-out paralel (2b/2c) dan repair cycle (4/4b) diimplementasikan di +.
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


class ReportJobGraphMixin:
    """Menyediakan eksekusi stub graph dan pembentukan checkpoint ReportRunState."""

    async def _execute_stub_graph(
        self,
        run: ReportRun,
        state: ReportRunState,
        job: Job,
        context: JobContext,
        now: datetime,
    ) -> tuple[ReportRun, ReportRunState, JobOutcome]:
        """
        Jalankan node graph dalam mode stub (scope).

        Setiap node saat ini adalah placeholder yang:
        1. Log node yang sedang dieksekusi.
        2. Update current_node/next_node di state.
        3. Simpan checkpoint (AID-001 §5.3: checkpoint setelah setiap node).
        4. Kembalikan success.

        LLM call aktual diimplementasikan di (Plan), (Write),
        (Evaluate/Repair), (Signal), (Persist atomik).

        Args:
            run: ReportRun entity dengan status ACTIVE.
            state: ReportRunState checkpoint awal.
            job: Job entity.
            context: JobContext.
            now: Waktu saat ini.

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
            # Di +, setiap node akan memanggil LLM atau service nyata.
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

    # Private helpers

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
        Di, kita hanya simpan ke store tanpa DB update .
        """
        payload_ref = await self._store.save(state)
        return payload_ref
