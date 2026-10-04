"""
domain/report_run.py
Domain model untuk `report_run` — unit outcome atomik dari workflow generasi laporan.

Satu `report_run` merepresentasikan satu upaya (attempt) menghasilkan laporan Markdown
Indonesia dan signal JSON dari satu paper. Model ini membawa lifecycle status, budget
LLM call, dan informasi scope tenant/user.

Referensi:
- FR-GEN-004: atomic outcome, max 30 LLM call, tiap call tertaut ke run_id
- FR-GEN-010: retry 4 jam setelah gagal
- FR-GEN-011: max 3 kali gagal per hari → FAILED_TERMINAL
- FR-GEN-018: timeout 30 menit per attempt → perlakukan sebagai satu kegagalan
- FR-GEN-019: output wajib Bahasa Indonesia
- BIZ-006: Markdown + Signal JSON wajib dipersist atomik; salah satu gagal = run belum berhasil
- AID-002: canonical lifecycle_status enum, budget ledger, immutability terminal state
- IC-LLM-001: bounded retry, schema validation tiap response, no fallback provider
"""

from __future__ import annotations

from compute_worker.domain.report_budget import ReportBudget
from compute_worker.domain.report_run_entity import ReportRun
from compute_worker.domain.report_run_types import (
    _TERMINAL_STATUSES,
    ATTEMPT_TIMEOUT_MINUTES,
    HARD_CALL_CAP,
    MAX_REPAIR_CYCLES,
    BudgetExhaustedError,
    InvalidStatusTransitionError,
    ReportRunStatus,
)


__all__ = [
    "ATTEMPT_TIMEOUT_MINUTES",
    "BudgetExhaustedError",
    "HARD_CALL_CAP",
    "InvalidStatusTransitionError",
    "MAX_REPAIR_CYCLES",
    "ReportBudget",
    "ReportRun",
    "ReportRunStatus",
]
