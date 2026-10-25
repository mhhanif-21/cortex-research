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
    """Budget immutable untuk batas panggilan LLM, repair dan deadline dalam satu attempt laporan."""

    hard_call_cap: int
    llm_calls_actual: int
    repair_remaining: int
    deadline_at: datetime

    @classmethod
    def create(cls, started_at: datetime) -> "ReportBudget":
        """Membentuk budget attempt baru dengan batas panggilan, repair dan deadline dari waktu mulai."""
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
        """True jika waktu saat ini sudah melewati deadline attempt."""
        now = datetime.now(tz=timezone.utc)
        deadline = self.deadline_at
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        return now > deadline

    def with_call_consumed(self) -> "ReportBudget":
        """Kembalikan budget baru dengan llm_calls_actual + 1."""
        if self.is_exhausted:
            raise BudgetExhaustedError(
                f"LLM call budget habis: {self.llm_calls_actual}/{self.hard_call_cap} "
                f"calls sudah digunakan (FR-GEN-004)."
            )
        return replace(self, llm_calls_actual=self.llm_calls_actual + 1)

    def with_repair_consumed(self) -> "ReportBudget":
        """Kembalikan budget baru dengan repair_remaining - 1."""
        new_remaining = max(0, self.repair_remaining - 1)
        return replace(self, repair_remaining=new_remaining)
