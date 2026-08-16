"""
domain/llm_port.py
===================
Port abstrak dan typed DTOs untuk LLM provider yang digunakan dalam
workflow generasi laporan (report generation workflow).

Desain mengikuti prinsip port/adapter (DP-002): ReportOrchestrator bergantung
hanya pada abstraksi ini, bukan pada implementasi Gemini konkret.

PENTING — tidak ada fallback provider:
  User memutuskan bahwa report generation hanya menggunakan Gemini.
  Tidak ada provider fallback untuk capability ini (IC-LLM-001, CDR-S5-001).
  Jika Gemini gagal terminal, outcome adalah FAILED_QUOTA atau FAILED_TERMINAL
  sesuai AID-001 §6, bukan fallback ke provider lain.

PENTING — no secret/CoT di log:
  SA-004: Full prompt/response adalah owner-only encrypted (90 hari).
  Field ini tidak masuk ke normal logs, LlmCallContext, atau ToolCallRecord.
  LlmError.message harus di-redact sebelum logging.

Referensi:
- IC-LLM-001   : Gemini only, no fallback, bounded retry, schema validate every response
- AID-003 §5   : Error taxonomy dengan retryability mapping
- AID-003 §8   : ToolCallRecord fields (call_id, run_id, node_id, hashes, latency)
- AID-016 §3   : Fixture families untuk deterministic test
- SA-004        : No secret/prompt/CoT leakage di logs
- CDR-S5-001   : Cerebras tidak digunakan; hanya Groq (ranking) dan Gemini (report)
"""

from __future__ import annotations

import enum
import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Union
from uuid import UUID


# ---------------------------------------------------------------------------
# Error taxonomy
# ---------------------------------------------------------------------------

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
    # Tidak ada fallback ke provider lain (CDR-S5-001)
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


# ---------------------------------------------------------------------------
# Call context (untuk tracing/lineage, bukan untuk prompt)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LlmCallContext:
    """
    Konteks tracing untuk satu LLM call.

    Digunakan untuk menulis ToolCallRecord (AID-003 §8) dan menghubungkan
    setiap call ke run/job/node yang memicunya. Tidak mengandung konten
    prompt atau paper (SA-004).

    Fields:
        run_id          : UUID ReportRun yang memicu call ini.
        job_id          : UUID job di job_queue (IC-JOB-001 source of truth).
        node_id         : ID node graph yang membuat call (misal "1_plan").
        call_id         : UUID unik untuk satu call attempt ini.
        tenant_id       : Scope tenant (untuk RLS dan audit).
        user_id         : Owner laporan.
        attempt         : Nomor attempt job (1-indexed).
        prompt_version  : Versi prompt template yang digunakan.
        model_version   : Versi/identifier model Gemini.
        schema_version  : Versi schema output yang diharapkan.
        input_hash      : SHA-256 dari input konten (bukan prompt penuh).
        fixture_id      : Opsional — diisi saat menggunakan fake/replay provider.
    """
    run_id: UUID
    job_id: UUID
    node_id: str
    call_id: UUID
    tenant_id: UUID
    user_id: UUID
    attempt: int
    prompt_version: str
    model_version: str
    schema_version: str
    input_hash: str
    fixture_id: Optional[str] = None
    trace_id: Optional[UUID] = None
    span_id: Optional[UUID] = None
    prompt_id: Optional[str] = None
    prompt_hash: Optional[str] = None
    parent_call_id: Optional[UUID] = None
    retry_number: int = 0
    deadline_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Request DTO
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LlmRequest:
    """
    Request ke provider LLM untuk satu node call.

    Memisahkan system_instruction (versioned, trusted) dari user_content
    (paper content, untrusted) sesuai AID-001 §1 dan SA-004.

    LLM tidak boleh:
    - Mengakses HTTP, DB, filesystem, atau object storage langsung (AID-003 §1)
    - Memodifikasi system instruction berdasarkan user_content
    - Membuat tool calls di luar allowlist

    Fields:
        system_instruction : Versioned system prompt dari prompt registry.
                             Tidak mengandung user content atau paper text.
        user_content       : Input untrusted dari paper/kandidat.
                             Dipisahkan dari system instruction.
        schema_id          : ID schema output yang diharapkan.
        schema_version     : Versi schema output.
        context            : Tracing context (bukan prompt content).
    """
    system_instruction: str
    user_content: str
    schema_id: str
    schema_version: str
    context: LlmCallContext

    def canonical_input_bytes(self) -> bytes:
        """Return the exact private payload represented by ``input_hash``."""
        payload = (
            self.system_instruction
            + "\n---\n"
            + self.user_content
            + "\n---\n"
            + self.schema_id
            + "@"
            + self.schema_version
        )
        return payload.encode("utf-8")

    def compute_input_hash(self) -> str:
        """
        Hitung SHA-256 dari konten input untuk lineage tracking.

        Mencakup system_instruction + user_content + schema_id + schema_version
        agar hash mencerminkan perubahan apapun pada input.
        Sort-key tidak diperlukan karena ini string concat deterministik.

        Returns:
            String "sha256:{hex}".
        """
        digest = hashlib.sha256(self.canonical_input_bytes()).hexdigest()
        return f"sha256:{digest}"


# ---------------------------------------------------------------------------
# Response DTO
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LlmResponse:
    """
    Response sukses dari provider LLM.

    raw_text mengandung output teks dari model. Schema validation
    dilakukan SETELAH LlmResponse diterima oleh node handler — bukan di
    dalam provider (IC-LLM-001: "schema validation after every response").

    Jika raw_text tidak lolos schema validation, node handler
    mengembalikannya ke repair gate (tahap 4b) atau terminal gate.

    SA-004: raw_text adalah owner-only encrypted content.
    Tidak boleh masuk ke normal logs. Provider hanya menyimpan hash.

    Fields:
        raw_text       : Output teks mentah dari provider.
        output_hash    : SHA-256 dari raw_text (untuk lineage/replay).
        schema_validated: False saat baru diterima; True setelah node handler
                          menjalankan validate_structured_output tool.
        latency_ms     : Latensi call dalam milliseconds.
        model          : Identifier model yang menghasilkan response.
        finish_reason  : Alasan provider berhenti (stop, length, safety, dll.).
    """
    raw_text: str
    output_hash: str
    schema_validated: bool
    latency_ms: int
    model: str
    finish_reason: str

    @classmethod
    def from_text(
        cls,
        raw_text: str,
        latency_ms: int,
        model: str,
        finish_reason: str = "stop",
        schema_validated: bool = False,
    ) -> "LlmResponse":
        """
        Factory method yang otomatis menghitung output_hash dari raw_text.

        Args:
            raw_text      : Output teks dari provider.
            latency_ms    : Latensi call.
            model         : Model identifier.
            finish_reason : Alasan berhenti (default "stop").
            schema_validated: Apakah schema sudah divalidasi (default False).

        Returns:
            LlmResponse dengan output_hash terisi.
        """
        digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        output_hash = f"sha256:{digest}"
        return cls(
            raw_text=raw_text,
            output_hash=output_hash,
            schema_validated=schema_validated,
            latency_ms=latency_ms,
            model=model,
            finish_reason=finish_reason,
        )


# ---------------------------------------------------------------------------
# Error DTO
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LlmError:
    """
    Error dari provider LLM dengan taxonomy yang definitif.

    Menggunakan error taxonomy AID-003 §5 sehingga handler dapat membuat
    keputusan retry/terminal tanpa branching ad-hoc di setiap node.

    SA-004: message harus di-redact sebelum logging — tidak boleh mengandung
    konten paper, prompt, atau data user yang bisa mengungkap informasi sensitif.

    Fields:
        code     : LlmErrorCode yang definitif.
        message  : Pesan error yang sudah di-redact (aman untuk log).
        retryable: True jika call dapat di-retry dalam run yang sama.
                   Derivasi dari code via is_retryable().
    """
    code: LlmErrorCode
    message: str
    retryable: bool

    @classmethod
    def from_code(cls, code: LlmErrorCode, message: str = "") -> "LlmError":
        """
        Factory yang otomatis mengisi retryable berdasarkan error taxonomy.

        Args:
            code   : LlmErrorCode yang sesuai.
            message: Pesan error yang sudah di-redact.

        Returns:
            LlmError dengan retryable=True/False sesuai taxonomy.
        """
        return cls(
            code=code,
            message=message,
            retryable=is_retryable(code),
        )


# ---------------------------------------------------------------------------
# Port abstrak
# ---------------------------------------------------------------------------

class ReportGenerationPort(ABC):
    """
    Port abstrak untuk satu LLM call dalam workflow generasi laporan.

    Contract penting (IC-LLM-001):
    1. TIDAK ADA provider fallback. Jika Gemini gagal, kembalikan LlmError
       dengan code yang sesuai. Handler yang memutuskan apakah retry atau terminal.
    2. Schema validation dilakukan setelah setiap response — tapi itu tanggung
       jawab node handler, bukan port ini.
    3. Full prompt/response adalah owner-only encrypted — port tidak log konten ini.
    4. Setiap call hanya satu attempt. Retry logic ada di node handler.

    Implementasi konkret:
    - FakeLlmProvider / ReplayLlmProvider (S5-T03, untuk test/CI)
    - GeminiAdapter (future, butuh API key dari S5-M01)

    Groq tidak digunakan untuk report generation (CDR-S5-001).
    Groq hanya digunakan untuk ranking LLM (sprint lain).
    """

    @property
    def model_version(self) -> Optional[str]:
        """Return the effective provider model when the adapter exposes it."""

        return None

    @abstractmethod
    async def generate(
        self,
        request: LlmRequest,
    ) -> Union[LlmResponse, LlmError]:
        """
        Kirim satu LLM call dan kembalikan response atau error.

        Args:
            request: LlmRequest dengan system instruction, user content,
                     schema info, dan tracing context.

        Returns:
            LlmResponse jika provider berhasil mengembalikan output.
            LlmError jika terjadi error (timeout, quota, validation, dll.)

        Tidak melempar exception — semua error path dikembalikan sebagai
        LlmError dengan code yang definitif.
        """
