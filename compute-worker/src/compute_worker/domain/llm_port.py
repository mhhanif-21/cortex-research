"""
domain/llm_port.py
Port abstrak dan typed DTOs untuk LLM provider yang digunakan dalam
workflow generasi laporan (report generation workflow).

Desain mengikuti prinsip port/adapter (DP-002): ReportOrchestrator bergantung
hanya pada abstraksi ini, bukan pada implementasi Gemini konkret.

PENTING — tidak ada fallback provider:
  User memutuskan bahwa report generation hanya menggunakan Gemini.
  Tidak ada provider fallback untuk capability ini (IC-LLM-001, CDR--001).
  Jika Gemini gagal terminal, outcome adalah FAILED_QUOTA atau FAILED_TERMINAL
  sesuai AID-001 §6, bukan fallback ke provider lain.

PENTING — no secret/CoT di log:
  SA-004: Full prompt/response adalah owner-only encrypted (90 hari).
  Field ini tidak masuk ke normal logs, LlmCallContext, atau ToolCallRecord.
  LlmError.message harus di-redact sebelum logging.

Referensi:
- IC-LLM-001: Gemini only, no fallback, bounded retry, schema validate every response
- AID-003 §5: Error taxonomy dengan retryability mapping
- AID-003 §8: ToolCallRecord fields (call_id, run_id, node_id, hashes, latency)
- AID-016 §3: Fixture families untuk deterministic test
- SA-004: No secret/prompt/CoT leakage di logs
- CDR--001: Cerebras tidak digunakan; hanya Groq (ranking) dan Gemini (report)
"""

from __future__ import annotations

from compute_worker.domain.llm_contracts import (
    LlmCallContext,
    LlmError,
    LlmRequest,
    LlmResponse,
    ReportGenerationPort,
)
from compute_worker.domain.llm_error_taxonomy import (
    _RETRYABLE_CODES,
    _TERMINAL_CODES,
    LlmErrorCode,
    is_retryable,
    is_terminal,
)


__all__ = [
    "LlmCallContext",
    "LlmError",
    "LlmErrorCode",
    "LlmRequest",
    "LlmResponse",
    "ReportGenerationPort",
    "is_retryable",
    "is_terminal",
]
