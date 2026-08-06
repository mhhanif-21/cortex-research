"""
domain/report_run.py
====================
Domain model untuk `report_run` — unit outcome atomik dari workflow generasi laporan.

Satu `report_run` merepresentasikan satu upaya (attempt) menghasilkan laporan Markdown
Indonesia dan signal JSON dari satu paper. Model ini membawa lifecycle status, budget
LLM call, dan informasi scope tenant/user.

Referensi:
- FR-GEN-004 : atomic outcome, max 30 LLM call, tiap call tertaut ke run_id
- FR-GEN-010 : retry 4 jam setelah gagal
- FR-GEN-011 : max 3 kali gagal per hari → FAILED_TERMINAL
- FR-GEN-018 : timeout 30 menit per attempt → perlakukan sebagai satu kegagalan
- FR-GEN-019 : output wajib Bahasa Indonesia
- BIZ-006    : Markdown + Signal JSON wajib dipersist atomik; salah satu gagal = run belum berhasil
- AID-002    : canonical lifecycle_status enum, budget ledger, immutability terminal state
- IC-LLM-001 : bounded retry, schema validation tiap response, no fallback provider
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Batas keras LLM call per attempt (FR-GEN-004, AID-002)
HARD_CALL_CAP: int = 30

# Batas maksimal repair cycle per attempt (AID-002: repair_remaining)
MAX_REPAIR_CYCLES: int = 3

# Durasi timeout satu attempt dalam menit (FR-GEN-018)
ATTEMPT_TIMEOUT_MINUTES: int = 30


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class BudgetExhaustedError(Exception):
    """
    Dilempar ketika `consume_llm_call()` dipanggil saat budget sudah habis.

    Alasan business: FR-GEN-004 menetapkan hard cap 30 LLM call per attempt.
    Melampaui cap berarti run tidak dapat dilanjutkan dan harus masuk
    FAILED_QUOTA atau FAILED_RETRYABLE tergantung context orchestrator.
    """


class InvalidStatusTransitionError(Exception):
    """
    Dilempar ketika transisi lifecycle tidak diizinkan.

    Alasan business: AID-002 — state terminal bersifat immutable.
    Re-drive laporan yang sudah FAILED_TERMINAL membuat job/run baru,
    bukan mengubah run yang sudah ada.
    """


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class ReportRunStatus(str, enum.Enum):
    """
    Lifecycle status untuk satu report_run.

    Nilai-nilai ini persis sesuai AID-002 canonical state envelope
    (field `lifecycle_status`) agar checkpoint state bisa di-serialize
    dan di-resume tanpa konversi tambahan.

    Status terminal (immutable setelah dicapai):
        SUCCEEDED, FAILED_TERMINAL, CANCELLED

    Status non-terminal (boleh bertransisi):
        ACTIVE, RECONCILING, CANCEL_REQUESTED,
        SUCCEEDED_PARTIAL, FAILED_RETRYABLE, FAILED_QUOTA
    """

    # Run sedang berjalan normal
    ACTIVE = "ACTIVE"

    # Run sedang merekonsiliasi child call yang statusnya UNKNOWN_OUTCOME
    # setelah crash/lease expiry (AID-002 section 6)
    RECONCILING = "RECONCILING"

    # Core telah mengirim cancel request; Worker akan berhenti di safe point
    CANCEL_REQUESTED = "CANCEL_REQUESTED"

    # Terminal: kedua output (Markdown + Signal JSON) valid dan dipersist atomik
    SUCCEEDED = "SUCCEEDED"

    # Internal orchestrator: partial progress tersimpan di checkpoint
    # BUKAN output user-facing; BIZ-006 melarang publikasi partial sebagai laporan selesai
    SUCCEEDED_PARTIAL = "SUCCEEDED_PARTIAL"

    # Non-terminal: gagal sementara, akan retry 4 jam kemudian (FR-GEN-010)
    FAILED_RETRYABLE = "FAILED_RETRYABLE"

    # Non-terminal: LLM budget habis sebelum run selesai (BIZ-008 quota guard)
    FAILED_QUOTA = "FAILED_QUOTA"

    # Terminal: 3 kali gagal dalam sehari → tidak akan di-retry otomatis (FR-GEN-011)
    FAILED_TERMINAL = "FAILED_TERMINAL"

    # Terminal: dibatalkan via Core cancel request
    CANCELLED = "CANCELLED"


# Set status yang bersifat terminal — tidak boleh bertransisi lagi
_TERMINAL_STATUSES = frozenset({
    ReportRunStatus.SUCCEEDED,
    ReportRunStatus.FAILED_TERMINAL,
    ReportRunStatus.CANCELLED,
})


# ---------------------------------------------------------------------------
# Value Objects
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ReportBudget:
    """
    Value object untuk melacak konsumsi LLM call dalam satu attempt.

    Bersifat immutable (frozen=True): setiap perubahan menghasilkan
    instance baru. Ini memastikan audit trail budget bisa ditelusuri
    tanpa mutasi in-place yang bisa menyembunyikan bug.

    Fields:
        hard_call_cap      : Batas keras LLM call — default 30 (FR-GEN-004).
        llm_calls_actual   : Jumlah call yang sudah benar-benar dieksekusi.
        repair_remaining   : Sisa siklus repair yang diizinkan (AID-002).
        deadline_at        : Batas waktu attempt ini. Melewati batas = timeout
                             yang diperlakukan sebagai satu kegagalan (FR-GEN-018).
    """

    hard_call_cap: int
    llm_calls_actual: int
    repair_remaining: int
    deadline_at: datetime

    @classmethod
    def create(cls, started_at: datetime) -> "ReportBudget":
        """
        Factory untuk membuat budget baru di awal attempt.

        Args:
            started_at: Waktu attempt dimulai. Deadline = started_at + 30 menit.
        """
        return cls(
            hard_call_cap=HARD_CALL_CAP,
            llm_calls_actual=0,
            repair_remaining=MAX_REPAIR_CYCLES,
            deadline_at=started_at + timedelta(minutes=ATTEMPT_TIMEOUT_MINUTES),
        )

    @property
    def calls_remaining(self) -> int:
        """Sisa call yang masih diizinkan sebelum cap tercapai."""
        return self.hard_call_cap - self.llm_calls_actual

    @property
    def is_exhausted(self) -> bool:
        """True jika LLM call sudah mencapai atau melampaui hard cap."""
        return self.llm_calls_actual >= self.hard_call_cap

    @property
    def is_deadline_exceeded(self) -> bool:
        """
        True jika waktu saat ini sudah melewati deadline attempt.

        Menggunakan timezone-aware comparison. Jika deadline tidak tz-aware,
        diperlakukan sebagai UTC untuk menghindari ambiguitas.
        """
        now = datetime.now(tz=timezone.utc)
        deadline = self.deadline_at
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        return now > deadline

    def with_call_consumed(self) -> "ReportBudget":
        """
        Kembalikan budget baru dengan llm_calls_actual + 1.

        Raises:
            BudgetExhaustedError: jika hard_call_cap sudah tercapai.
        """
        if self.is_exhausted:
            raise BudgetExhaustedError(
                f"LLM call budget habis: {self.llm_calls_actual}/{self.hard_call_cap} "
                f"calls sudah digunakan (FR-GEN-004)."
            )
        return replace(self, llm_calls_actual=self.llm_calls_actual + 1)

    def with_repair_consumed(self) -> "ReportBudget":
        """
        Kembalikan budget baru dengan repair_remaining - 1.

        Tidak melempar error jika repair_remaining sudah 0;
        orchestrator yang memutuskan apakah melanjutkan atau mark failed.
        """
        new_remaining = max(0, self.repair_remaining - 1)
        return replace(self, repair_remaining=new_remaining)


# ---------------------------------------------------------------------------
# Entity
# ---------------------------------------------------------------------------

@dataclass
class ReportRun:
    """
    Entity utama yang merepresentasikan satu attempt generasi laporan.

    Satu `report_run` adalah unit outcome atomik (BIZ-006):
    - Harus menghasilkan laporan Markdown Indonesia DAN signal JSON
    - Keduanya dipersist bersama dalam satu transaksi atomik (S5-T07)
    - Jika salah satu gagal/tidak valid, seluruh run belum berhasil

    Satu run boleh terdiri dari banyak LLM call (plan, extract, filter,
    write, evaluate, repair, signal) tapi dibatasi max 30 call total.

    Fields:
        run_id             : UUID unik untuk run ini.
        job_id             : UUID job di job_queue yang memiliki run ini.
        tenant_id          : Scope tenant untuk isolasi data.
        user_id            : User yang memiliki run ini.
        paper_revision_id  : "arxiv:{id}{revision}" — business key paper.
        status             : Lifecycle status saat ini.
        attempt            : Nomor attempt (dimulai dari 1). Mirror dari job.attempt_count.
        budget             : Budget LLM call untuk attempt ini.
        created_at         : Waktu run ini dibuat.
        updated_at         : Waktu terakhir state berubah.
        parent_run_id      : UUID run sebelumnya jika ini adalah re-drive (AID-002).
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

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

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
            run_id            : UUID unik run baru ini.
            job_id            : UUID job yang memicu run ini.
            tenant_id         : Scope tenant.
            user_id           : Owner run.
            paper_revision_id : Canonical ID paper (format: "arxiv:{id}{rev}").
            attempt           : Nomor attempt, dimulai dari 1.
            started_at        : Waktu attempt dimulai; dipakai menghitung deadline.
            parent_run_id     : UUID run sebelumnya untuk re-drive audit (opsional).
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

    # ------------------------------------------------------------------
    # Budget operations
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Lifecycle transitions
    # ------------------------------------------------------------------

    def mark_succeeded(self, now: Optional[datetime] = None) -> "ReportRun":
        """
        Transisi ke SUCCEEDED.

        Hanya boleh dipanggil setelah kedua output (Markdown + Signal JSON)
        tervalidasi dan siap untuk atomic persist (S5-T07, BIZ-006).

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
            now   : Waktu saat ini untuk updated_at.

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

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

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
