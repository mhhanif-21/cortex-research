"""Taxonomy error provider LLM dan helper retryability sesuai AID-003."""

from __future__ import annotations

import enum


class LlmErrorCode(str, enum.Enum):
    """
    Taxonomy error provider LLM sesuai AID-003 §5.

    Setiap code memiliki retryability yang definitif sehingga handler
    dapat membuat keputusan tanpa branching ad-hoc.

    Mapping ke ReportRunStatus (AID-002):
    - QUOTA_EXHAUSTED → ReportRunStatus.FAILED_QUOTA
    - SECURITY_BLOCKED → ReportRunStatus.FAILED_TERMINAL
    - TIMEOUT / RATE_LIMITED / UPSTREAM_5XX → ReportRunStatus.FAILED_RETRYABLE
    - UNKNOWN → ReportRunStatus.RECONCILING sebelum retry
    """
    # Schema/validation — tidak retryable; dikembalikan ke repair gate
    VALIDATION_ERROR = "VALIDATION_ERROR"

    # 429 rate limit — retryable dengan exponential backoff + jitter
    RATE_LIMITED = "RATE_LIMITED"

    # Provider timeout — retryable satu kali secara bounded
    TIMEOUT = "TIMEOUT"

    # Attempt deadline reached; terminal for the current execution boundary.
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"

    # Quota habis — fail closed, tidak ada retry untuk run ini (IC-LLM-001)
    # Tidak ada fallback ke provider lain (CDR--001)
    QUOTA_EXHAUSTED = "QUOTA_EXHAUSTED"

    # Provider 5xx — retryable dengan bounded retry
    UPSTREAM_5XX = "UPSTREAM_5XX"

    # Input mengandung konten yang diblokir (safety filter) — terminal, audit
    # SA-004: alasan spesifik tidak disimpan di log normal
    SECURITY_BLOCKED = "SECURITY_BLOCKED"

    # Input tidak didukung provider (format, size, dll.) — terminal
    UNSUPPORTED_INPUT = "UNSUPPORTED_INPUT"

    # Outcome tidak diketahui — wajib reconcile sebelum retry
    UNKNOWN = "UNKNOWN"


# Mapping retryability per error code (AID-003 §5)
_RETRYABLE_CODES: frozenset[LlmErrorCode] = frozenset({
    LlmErrorCode.RATE_LIMITED,
    LlmErrorCode.TIMEOUT,
    LlmErrorCode.UPSTREAM_5XX,
})

_TERMINAL_CODES: frozenset[LlmErrorCode] = frozenset({
    LlmErrorCode.QUOTA_EXHAUSTED,
    LlmErrorCode.SECURITY_BLOCKED,
    LlmErrorCode.UNSUPPORTED_INPUT,
})


def is_retryable(code: LlmErrorCode) -> bool:
    """True jika error code ini dapat di-retry dalam run yang sama."""
    return code in _RETRYABLE_CODES


def is_terminal(code: LlmErrorCode) -> bool:
    """True jika error code ini menyebabkan run terminal tanpa retry."""
    return code in _TERMINAL_CODES
