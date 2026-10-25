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
    """Entity utama yang merepresentasikan satu attempt generasi laporan."""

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
        """Membentuk run laporan baru berstatus ACTIVE dengan scope dan budget awal yang lengkap."""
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
        """Catat satu LLM call aktual dan kembalikan run baru dengan budget diperbarui."""
        self._assert_not_terminal("consume_llm_call")
        new_budget = self.budget.with_call_consumed()
        return self._with_budget(new_budget, now)

    def consume_repair_cycle(self, now: Optional[datetime] = None) -> "ReportRun":
        """Catat satu repair cycle. Mengecek budget LLM juga (repair tetap pakai call)."""
        self._assert_not_terminal("consume_repair_cycle")
        budget_after_call = self.budget.with_call_consumed()
        budget_after_repair = budget_after_call.with_repair_consumed()
        return self._with_budget(budget_after_repair, now)

    # Lifecycle transitions

    def mark_succeeded(self, now: Optional[datetime] = None) -> "ReportRun":
        """Transisi ke SUCCEEDED."""
        self._assert_not_terminal("mark_succeeded")
        return self._with_status(ReportRunStatus.SUCCEEDED, now)

    def mark_failed_retryable(
        self, reason: str, now: Optional[datetime] = None
    ) -> "ReportRun":
        """Transisi ke FAILED_RETRYABLE (kegagalan sementara)."""
        self._assert_not_terminal("mark_failed_retryable")
        return self._with_status(ReportRunStatus.FAILED_RETRYABLE, now)

    def mark_failed_quota(self, now: Optional[datetime] = None) -> "ReportRun":
        """Transisi ke FAILED_QUOTA saat LLM budget habis sebelum run selesai."""
        self._assert_not_terminal("mark_failed_quota")
        return self._with_status(ReportRunStatus.FAILED_QUOTA, now)

    def mark_failed_terminal(
        self, reason: str, now: Optional[datetime] = None
    ) -> "ReportRun":
        """Transisi ke FAILED_TERMINAL — run tidak akan di-retry secara otomatis."""
        self._assert_not_terminal("mark_failed_terminal")
        return self._with_status(ReportRunStatus.FAILED_TERMINAL, now)

    def mark_cancelled(self, now: Optional[datetime] = None) -> "ReportRun":
        """Transisi ke CANCELLED setelah Core mengirim cancel request."""
        self._assert_not_terminal("mark_cancelled")
        return self._with_status(ReportRunStatus.CANCELLED, now)

    def mark_reconciling(self, now: Optional[datetime] = None) -> "ReportRun":
        """Transisi ke RECONCILING saat worker baru mengambil alih lease yang expired."""
        self._assert_not_terminal("mark_reconciling")
        return self._with_status(ReportRunStatus.RECONCILING, now)

    def mark_active_after_reconciliation(
        self, now: Optional[datetime] = None
    ) -> "ReportRun":
        """Kembali ke ACTIVE setelah rekonsiliasi berhasil."""
        if self.status != ReportRunStatus.RECONCILING:
            raise InvalidStatusTransitionError(
                f"Tidak bisa kembali ke ACTIVE dari status {self.status!r}. "
                "Transisi ini hanya valid dari RECONCILING."
            )
        return self._with_status(ReportRunStatus.ACTIVE, now)

    # Queries

    def is_terminal(self) -> bool:
        """True jika status sudah terminal dan tidak bisa bertransisi lagi."""
        return self.status in _TERMINAL_STATUSES

    def is_active(self) -> bool:
        """True jika run sedang dalam state yang bisa menerima LLM call."""
        return self.status == ReportRunStatus.ACTIVE

    # Private helpers

    def _assert_not_terminal(self, operation: str) -> None:
        """Pastikan run belum terminal sebelum melakukan operasi apa pun."""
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
