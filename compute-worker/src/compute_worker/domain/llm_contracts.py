"""Typed DTO dan port abstrak untuk satu LLM call pada report generation."""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Union
from uuid import UUID

from compute_worker.domain.llm_error_taxonomy import LlmErrorCode, is_retryable


# Call context (untuk tracing/lineage, bukan untuk prompt)

@dataclass(frozen=True)
class LlmCallContext:
    """Konteks lineage satu panggilan LLM dengan scope dan hash input tanpa konten prompt atau paper."""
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


# Request DTO

@dataclass(frozen=True)
class LlmRequest:
    """Permintaan LLM yang memisahkan instruksi sistem terpercaya dari konten paper tidak terpercaya."""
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
        """Hitung SHA-256 dari konten input untuk lineage tracking."""
        digest = hashlib.sha256(self.canonical_input_bytes()).hexdigest()
        return f"sha256:{digest}"


# Response DTO

@dataclass(frozen=True)
class LlmResponse:
    """Respons mentah LLM beserta hash dan latensi yang tetap memerlukan validasi kontrak setelah diterima."""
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
        """Membentuk respons LLM beserta hash output yang dihitung dari teks mentahnya."""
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


# Error DTO

@dataclass(frozen=True)
class LlmError:
    """Kesalahan provider dengan kode, pesan tersensor dan kebijakan retry yang ditentukan taksonomi."""
    code: LlmErrorCode
    message: str
    retryable: bool

    @classmethod
    def from_code(cls, code: LlmErrorCode, message: str = "") -> "LlmError":
        """Membentuk error LLM dengan retryability yang diturunkan dari kode taksonomi kegagalan."""
        return cls(
            code=code,
            message=message,
            retryable=is_retryable(code),
        )


# Port abstrak

class ReportGenerationPort(ABC):
    """Port satu attempt LLM laporan tanpa fallback provider atau pencatatan payload mentah."""

    @property
    def model_version(self) -> Optional[str]:
        """Return the effective provider model when the adapter exposes it."""

        return None

    @abstractmethod
    async def generate(
        self,
        request: LlmRequest,
    ) -> Union[LlmResponse, LlmError]:
        """Mengirim satu attempt LLM dan mengembalikan respons atau error bertipe tanpa melempar kegagalan provider."""
