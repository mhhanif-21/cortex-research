"""Entity ReportRun dengan operasi budget dan transisi lifecycle."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from compute_worker.domain.report_budget import ReportBudget
from compute_worker.domain.report_run_types import (
    _TERMINAL_STATUSES,
    InvalidStatusTransitionError,
    ReportRunStatus,
)


# Entity

@dataclass
class ReportRun:
    """
    Entity utama yang merepresentasikan satu attempt generasi laporan.

    Satu `report_run` adalah unit outcome atomik (BIZ-006):
    - Harus menghasilkan laporan Markdown Indonesia DAN signal JSON
    - Keduanya dipersist bersama dalam satu transaksi atomik 
    - Jika salah satu gagal/tidak valid, seluruh run belum berhasil

    Satu run boleh terdiri dari banyak LLM call (plan, extract, filter,
    write, evaluate, repair, signal) tapi dibatasi max 30 call total.

    Fields:
        run_id: UUID unik untuk run ini.
        job_id: UUID job di job_queue yang memiliki run ini.
        tenant_id: Scope tenant untuk isolasi data.
        user_id: User yang memiliki run ini.
        paper_revision_id: "arxiv:{id}{revision}" — business key paper.
        status: Lifecycle status saat ini.
        attempt: Nomor attempt (dimulai dari 1). Mirror dari job.attempt_count.
        budget: Budget LLM call untuk attempt ini.
        created_at: Waktu run ini dibuat.
        updated_at: Waktu terakhir state berubah.
        parent_run_id: UUID run sebelumnya jika ini adalah re-drive (AID-002).
                             None untuk run pertama.
    """

    run_id: UUID
    job_id: UUID
    tenant_id: UUID
    user_id: UUID
    paper_revision_id: str
    status: ReportRunStatus
    attempt: int
    budget: ReportBudget
    created_at: datetime
    updated_at: datetime
    parent_run_id: Optional[UUID] = None

    # Factory

    @classmethod
    def create(
        cls,
        run_id: UUID,
        job_id: UUID,
        tenant_id: UUID,
        user_id: UUID,
        paper_revision_id: str,
        attempt: int,
        started_at: datetime,
        parent_run_id: Optional[UUID] = None,
    ) -> "ReportRun":
        """
        Buat ReportRun baru dalam status ACTIVE dengan budget penuh.

        Args:
            run_id: UUID unik run baru ini.
            job_id: UUID job yang memicu run ini.
            tenant_id: Scope tenant.
            user_id: Owner run.
            paper_revision_id: Canonical ID paper (format: "arxiv:{id}{rev}").
            attempt: Nomor attempt, dimulai dari 1.
            started_at: Waktu attempt dimulai; dipakai menghitung deadline.
            parent_run_id: UUID run sebelumnya untuk re-drive audit (opsional).
        """
        budget = ReportBudget.create(started_at=started_at)
        return cls(
            run_id=run_id,
            job_id=job_id,
            tenant_id=tenant_id,
            user_id=user_id,
            paper_revision_id=paper_revision_id,
            status=ReportRunStatus.ACTIVE,
            attempt=attempt,
            budget=budget,
            created_at=started_at,
            updated_at=started_at,
            parent_run_id=parent_run_id,
        )

    # Budget operations

    def consume_llm_call(self, now: Optional[datetime] = None) -> "ReportRun":
        """
        Catat satu LLM call aktual dan kembalikan run baru dengan budget diperbarui.

        Orchestrator memanggil ini sebelum setiap LLM call untuk memastikan
        budget tidak dilampaui. Jika budget habis, BudgetExhaustedError dilempar
        dan orchestrator harus menandai run sebagai FAILED_QUOTA.

        Args:
            now: Waktu saat ini (untuk updated_at). Default: datetime.now(UTC).

        Returns:
            ReportRun baru dengan llm_calls_actual + 1.

        Raises:
            BudgetExhaustedError: jika hard_call_cap sudah tercapai (FR-GEN-004).
            InvalidStatusTransitionError: jika status sudah terminal.
        """
        self._assert_not_terminal("consume_llm_call")
        new_budget = self.budget.with_call_consumed()
        return self._with_budget(new_budget, now)

    def consume_repair_cycle(self, now: Optional[datetime] = None) -> "ReportRun":
        """
        Catat satu repair cycle. Mengecek budget LLM juga (repair tetap pakai call).

        Args:
            now: Waktu saat ini untuk updated_at.

        Returns:
            ReportRun baru dengan repair_remaining - 1 dan llm_calls_actual + 1.

        Raises:
            BudgetExhaustedError: jika LLM call budget sudah habis.
            InvalidStatusTransitionError: jika status sudah terminal.
        """
        self._assert_not_terminal("consume_repair_cycle")
        budget_after_call = self.budget.with_call_consumed()
        budget_after_repair = budget_after_call.with_repair_consumed()
        return self._with_budget(budget_after_repair, now)

    # Lifecycle transitions

    def mark_succeeded(self, now: Optional[datetime] = None) -> "ReportRun":
        """
        Transisi ke SUCCEEDED.

        Hanya boleh dipanggil setelah kedua output (Markdown + Signal JSON)
        tervalidasi dan siap untuk atomic persist (, BIZ-006).

        Raises:
            InvalidStatusTransitionError: jika status sudah terminal.
        """
        self._assert_not_terminal("mark_succeeded")
        return self._with_status(ReportRunStatus.SUCCEEDED, now)

    def mark_failed_retryable(
        self, reason: str, now: Optional[datetime] = None
    ) -> "ReportRun":
        """
        Transisi ke FAILED_RETRYABLE (kegagalan sementara).

        Orchestrator menggunakan ini untuk kegagalan yang bisa di-retry
        4 jam kemudian (FR-GEN-010), misalnya network error, schema mismatch
        sementara, atau provider timeout yang belum mencapai batas attempt.

        Args:
            reason: Kode atau deskripsi singkat alasan kegagalan (tidak boleh
                    memuat secret/chain-of-thought — SA-004).
            now: Waktu saat ini untuk updated_at.

        Raises:
            InvalidStatusTransitionError: jika status sudah terminal.
        """
        self._assert_not_terminal("mark_failed_retryable")
        return self._with_status(ReportRunStatus.FAILED_RETRYABLE, now)

    def mark_failed_quota(self, now: Optional[datetime] = None) -> "ReportRun":
        """
        Transisi ke FAILED_QUOTA saat LLM budget habis sebelum run selesai.

        Berbeda dari FAILED_RETRYABLE: FAILED_QUOTA menandakan run tidak bisa
        dilanjutkan pada attempt ini karena hard cap tercapai (FR-GEN-004, BIZ-008).
        Orchestrator yang memutuskan apakah men-schedule retry berdasarkan
        ketersediaan quota hari berikutnya.

        Raises:
            InvalidStatusTransitionError: jika status sudah terminal.
        """
        self._assert_not_terminal("mark_failed_quota")
        return self._with_status(ReportRunStatus.FAILED_QUOTA, now)

    def mark_failed_terminal(
        self, reason: str, now: Optional[datetime] = None
    ) -> "ReportRun":
        """
        Transisi ke FAILED_TERMINAL — run tidak akan di-retry secara otomatis.

        Dipanggil ketika attempt ke-3 dalam sehari gagal (FR-GEN-011),
        atau jika kegagalan bersifat permanen (misalnya paper tidak valid).
        Status ini immutable: re-drive harus membuat ReportRun baru
        dengan parent_run_id menunjuk ke run ini.

        Args:
            reason: Kode atau deskripsi singkat (tanpa secret/chain-of-thought).

        Raises:
            InvalidStatusTransitionError: jika status sudah terminal.
        """
        self._assert_not_terminal("mark_failed_terminal")
        return self._with_status(ReportRunStatus.FAILED_TERMINAL, now)

    def mark_cancelled(self, now: Optional[datetime] = None) -> "ReportRun":
        """
        Transisi ke CANCELLED setelah Core mengirim cancel request.

        Worker berhenti di safe point, menyimpan checkpoint final,
        lalu memanggil ini untuk menutup run secara eksplisit.

        Raises:
            InvalidStatusTransitionError: jika status sudah terminal.
        """
        self._assert_not_terminal("mark_cancelled")
        return self._with_status(ReportRunStatus.CANCELLED, now)

    def mark_reconciling(self, now: Optional[datetime] = None) -> "ReportRun":
        """
        Transisi ke RECONCILING saat worker baru mengambil alih lease yang expired.

        Worker baru memverifikasi status child call yang UNKNOWN_OUTCOME
        sebelum melanjutkan. Setelah rekonsiliasi selesai, status kembali ke ACTIVE.

        Raises:
            InvalidStatusTransitionError: jika status sudah terminal.
        """
        self._assert_not_terminal("mark_reconciling")
        return self._with_status(ReportRunStatus.RECONCILING, now)

    def mark_active_after_reconciliation(
        self, now: Optional[datetime] = None
    ) -> "ReportRun":
        """
        Kembali ke ACTIVE setelah rekonsiliasi berhasil.

        Raises:
            InvalidStatusTransitionError: jika status bukan RECONCILING atau sudah terminal.
        """
        if self.status != ReportRunStatus.RECONCILING:
            raise InvalidStatusTransitionError(
                f"Tidak bisa kembali ke ACTIVE dari status {self.status!r}. "
                "Transisi ini hanya valid dari RECONCILING."
            )
        return self._with_status(ReportRunStatus.ACTIVE, now)

    # Queries

    def is_terminal(self) -> bool:
        """
        True jika status sudah terminal dan tidak bisa bertransisi lagi.

        Status terminal: SUCCEEDED, FAILED_TERMINAL, CANCELLED.
        Re-drive pada run terminal harus membuat ReportRun baru (AID-002).
        """
        return self.status in _TERMINAL_STATUSES

    def is_active(self) -> bool:
        """True jika run sedang dalam state yang bisa menerima LLM call."""
        return self.status == ReportRunStatus.ACTIVE

    # Private helpers

    def _assert_not_terminal(self, operation: str) -> None:
        """
        Pastikan run belum terminal sebelum melakukan operasi apa pun.

        Keamanan: mencegah mutasi double pada run yang sudah selesai,
        yang bisa menyebabkan data inconsistency di checkpoint atau DB.
        """
        if self.is_terminal():
            raise InvalidStatusTransitionError(
                f"Operasi '{operation}' tidak diizinkan: run {self.run_id!r} "
                f"sudah dalam status terminal {self.status!r} (AID-002: terminal state immutable)."
            )

    def _with_status(
        self, new_status: ReportRunStatus, now: Optional[datetime]
    ) -> "ReportRun":
        """Buat salinan run dengan status baru dan updated_at diperbarui."""
        ts = now or datetime.now(tz=timezone.utc)
        return ReportRun(
            run_id=self.run_id,
            job_id=self.job_id,
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            paper_revision_id=self.paper_revision_id,
            status=new_status,
            attempt=self.attempt,
            budget=self.budget,
            created_at=self.created_at,
            updated_at=ts,
            parent_run_id=self.parent_run_id,
        )

    def _with_budget(
        self, new_budget: ReportBudget, now: Optional[datetime]
    ) -> "ReportRun":
        """Buat salinan run dengan budget baru dan updated_at diperbarui."""
        ts = now or datetime.now(tz=timezone.utc)
        return ReportRun(
            run_id=self.run_id,
            job_id=self.job_id,
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            paper_revision_id=self.paper_revision_id,
            status=self.status,
            attempt=self.attempt,
            budget=new_budget,
            created_at=self.created_at,
            updated_at=ts,
            parent_run_id=self.parent_run_id,
        )
