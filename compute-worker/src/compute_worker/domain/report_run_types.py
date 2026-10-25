"""Konstanta, exception, dan lifecycle status untuk domain report_run."""

from __future__ import annotations

import enum


# Constants

# Batas keras LLM call per attempt (FR-GEN-004, AID-002)
HARD_CALL_CAP: int = 30

# Batas maksimal repair cycle per attempt (AID-002: repair_remaining)
MAX_REPAIR_CYCLES: int = 3

# Durasi timeout satu attempt dalam menit (FR-GEN-018)
ATTEMPT_TIMEOUT_MINUTES: int = 30


# Errors

class BudgetExhaustedError(Exception):
    """Dilempar ketika `consume_llm_call` dipanggil saat budget sudah habis."""


class InvalidStatusTransitionError(Exception):
    """Dilempar ketika transisi lifecycle tidak diizinkan."""


# Enums

class ReportRunStatus(str, enum.Enum):
    """Lifecycle status untuk satu report_run."""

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
