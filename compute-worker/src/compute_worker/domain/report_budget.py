"""Value object immutable untuk pelacakan budget LLM call per attempt."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from compute_worker.domain.report_run_types import (
    ATTEMPT_TIMEOUT_MINUTES,
    HARD_CALL_CAP,
    MAX_REPAIR_CYCLES,
    BudgetExhaustedError,
)


# Value Objects

@dataclass(frozen=True)
class ReportBudget:
    """
    Value object untuk melacak konsumsi LLM call dalam satu attempt.

    Bersifat immutable (frozen=True): setiap perubahan menghasilkan
    instance baru. Ini memastikan audit trail budget bisa ditelusuri
    tanpa mutasi in-place yang bisa menyembunyikan bug.

    Fields:
        hard_call_cap: Batas keras LLM call — default 30 (FR-GEN-004).
        llm_calls_actual: Jumlah call yang sudah benar-benar dieksekusi.
        repair_remaining: Sisa siklus repair yang diizinkan (AID-002).
        deadline_at: Batas waktu attempt ini. Melewati batas = timeout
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
