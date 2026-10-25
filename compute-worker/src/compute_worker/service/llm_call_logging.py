"""Pencatat lineage LLM tersensor dan dekorator pemanggilan provider."""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from datetime import datetime
from typing import Mapping, Optional, Sequence
from uuid import UUID

from compute_worker.domain.digests import sha256_text as _sha256_text
from compute_worker.domain.llm_lineage import (
    LlmCallLineageRecord,
    LlmCallLogRepository,
    LlmCallStatus,
    ValidationStatus,
    utc_now,
)
from compute_worker.domain.llm_port import (
    LlmError,
    LlmErrorCode,
    LlmRequest,
    LlmResponse,
    ReportGenerationPort,
)


REDACTION_VERSION = "redaction.v1"
REDACTED_VALUE = "[REDACTED]"
_SENSITIVE_KEY_PARTS = (
    "token",
    "api_key",
    "apikey",
    "password",
    "secret",
    "authorization",
    "credential",
    "prompt",
    "response",
    "reasoning",
    "chain_of_thought",
    "chainofthought",
    "cot",
)


def redact_metadata(metadata: Mapping[str, object]) -> dict[str, object]:
    """Recursively redact sensitive metadata before normal-log persistence."""

    def redact_value(key: str, value: object) -> object:
        """Menyensor nilai metadata bersarang sebelum record panggilan LLM disimpan."""
        normalized_key = key.lower().replace("-", "_")
        if any(part in normalized_key for part in _SENSITIVE_KEY_PARTS):
            return REDACTED_VALUE
        if isinstance(value, Mapping):
            return {
                str(child_key): redact_value(str(child_key), child_value)
                for child_key, child_value in value.items()
            }
        if isinstance(value, list):
            return [redact_value(key, item) for item in value]
        if isinstance(value, tuple):
            return tuple(redact_value(key, item) for item in value)
        return value

    return {
        str(key): redact_value(str(key), value)
        for key, value in metadata.items()
    }


class LlmCallLogger:
    """Create and transition redacted lineage records."""

    def __init__(
        self,
        repository: LlmCallLogRepository,
        redaction_version: str = REDACTION_VERSION,
    ) -> None:
        """Mengikat repository, redaction_version untuk operasi LlmCallLogger."""
        self._repository = repository
        self._redaction_version = redaction_version

    def requested(
        self,
        request: LlmRequest,
        *,
        provider: str,
        prompt_id: Optional[str] = None,
        input_schema_id: Optional[str] = None,
        input_schema_version: Optional[str] = None,
        evidence_refs: Sequence[str] = (),
        metadata: Optional[Mapping[str, object]] = None,
        started_at: Optional[datetime] = None,
    ) -> LlmCallLineageRecord:
        """Persist REQUESTED before invoking the provider."""
        context = request.context
        record = LlmCallLineageRecord(
            call_id=context.call_id,
            parent_call_id=context.parent_call_id,
            run_id=context.run_id,
            job_id=context.job_id,
            tenant_id=context.tenant_id,
            user_id=context.user_id,
            trace_id=context.trace_id or context.run_id,
            span_id=context.span_id or context.call_id,
            node_id=context.node_id,
            attempt=context.attempt,
            provider=provider,
            model_version=context.model_version,
            prompt_id=prompt_id or context.prompt_id or context.node_id,
            prompt_version=context.prompt_version,
            # Registry callers provide the hash of the complete immutable
            # bundle. The fallback preserves lineage compatibility for
            # pre-registry callers and existing deterministic fixtures.
            prompt_hash=context.prompt_hash or _sha256_text(request.system_instruction),
            input_schema_id=input_schema_id,
            input_schema_version=input_schema_version,
            output_schema_id=request.schema_id,
            output_schema_version=request.schema_version,
            input_hash=request.compute_input_hash(),
            output_hash=None,
            status=LlmCallStatus.REQUESTED,
            validation_status=ValidationStatus.NOT_RUN,
            validation_finding_codes=(),
            evidence_refs=tuple(evidence_refs),
            started_at=started_at or utc_now(),
            completed_at=None,
            latency_ms=None,
            input_tokens=None,
            output_tokens=None,
            cost_estimate=None,
            retry_number=context.retry_number,
            error_category=None,
            raw_payload_ref=None,
            redaction_version=self._redaction_version,
            redacted_metadata=redact_metadata(metadata or {}),
        )
        self._repository.create(record)
        return record

    def complete_success(
        self,
        call_id: UUID,
        *,
        output_hash: str,
        latency_ms: int,
        input_tokens: Optional[int] = None,
        output_tokens: Optional[int] = None,
        cost_estimate: Optional[float] = None,
        completed_at: Optional[datetime] = None,
    ) -> LlmCallLineageRecord:
        """Mark a provider response known and successful."""
        return self._transition(
            call_id,
            status=LlmCallStatus.SUCCEEDED,
            output_hash=output_hash,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_estimate=cost_estimate,
            completed_at=completed_at or utc_now(),
        )

    def complete_failure(
        self,
        call_id: UUID,
        *,
        error_category: str,
        latency_ms: int,
        unknown_outcome: bool = False,
        completed_at: Optional[datetime] = None,
    ) -> LlmCallLineageRecord:
        """Mark a failed or unknowable provider outcome without its message."""
        return self._transition(
            call_id,
            status=LlmCallStatus.UNKNOWN if unknown_outcome else LlmCallStatus.FAILED,
            error_category=error_category,
            latency_ms=latency_ms,
            completed_at=completed_at or utc_now(),
        )

    def reconcile(
        self,
        call_id: UUID,
        *,
        final_status: LlmCallStatus,
        output_hash: Optional[str] = None,
        completed_at: Optional[datetime] = None,
    ) -> LlmCallLineageRecord:
        """Close UNKNOWN only after an external/provider reconciliation result."""
        if final_status not in (LlmCallStatus.SUCCEEDED, LlmCallStatus.FAILED):
            raise ValueError("final_status must be SUCCEEDED or FAILED")
        if final_status is LlmCallStatus.SUCCEEDED and output_hash is None:
            raise ValueError("successful reconciliation requires output_hash")
        return self._transition(
            call_id,
            status=LlmCallStatus.RECONCILED,
            reconciled_status=final_status,
            output_hash=output_hash,
            completed_at=completed_at or utc_now(),
        )

    def reconcile_if_unknown(
        self,
        call_id: UUID,
        *,
        final_status: LlmCallStatus,
        output_hash: Optional[str] = None,
        completed_at: Optional[datetime] = None,
    ) -> LlmCallLineageRecord:
        """Merekonsiliasi outcome UNKNOWN tanpa mengubah histori attempt dengan kegagalan yang sudah diketahui."""
        record = self._get(call_id)
        if record.status is not LlmCallStatus.UNKNOWN:
            return record
        return self.reconcile(
            call_id,
            final_status=final_status,
            output_hash=output_hash,
            completed_at=completed_at,
        )

    def record_validation(
        self,
        call_id: UUID,
        *,
        status: ValidationStatus,
        finding_codes: Sequence[str] = (),
        evidence_refs: Sequence[str] = (),
    ) -> LlmCallLineageRecord:
        """Attach schema/quality result without changing call lifecycle status."""
        record = self._get(call_id)
        updated = replace(
            record,
            validation_status=status,
            validation_finding_codes=tuple(finding_codes),
            evidence_refs=tuple(evidence_refs) or record.evidence_refs,
        )
        self._repository.replace(updated)
        return updated

    def _get(self, call_id: UUID) -> LlmCallLineageRecord:
        """Mengambil record lineage berdasarkan identitas panggilan yang sedang direkonsiliasi."""
        record = self._repository.get(call_id)
        if record is None:
            raise KeyError(f"unknown call_id: {call_id}")
        return record

    def _transition(self, call_id: UUID, **changes: object) -> LlmCallLineageRecord:
        """Menerapkan transisi status record lineage melalui repository yang terikat."""
        record = self._get(call_id)
        updated = replace(record, **changes)
        self._repository.replace(updated)
        return updated


class LoggedReportGenerationPort(ReportGenerationPort):
    """Decorate one provider port with REQUESTED and terminal lineage logging."""

    def __init__(
        self,
        provider: ReportGenerationPort,
        logger: LlmCallLogger,
        *,
        provider_name: str,
    ) -> None:
        """Mengikat provider, logger, provider_name untuk operasi LoggedReportGenerationPort."""
        self._provider = provider
        self._logger = logger
        self._provider_name = provider_name

    @property
    def model_version(self) -> Optional[str]:
        """Expose the wrapped provider model to graph lineage construction."""

        return self._provider.model_version

    async def generate(self, request: LlmRequest) -> LlmResponse | LlmError:
        """Menjalankan generasi laporan sambil mencatat jejak pemanggilan LLM."""
        started_at = utc_now()
        started_monotonic = time.monotonic()
        # Penulisan lineage menyentuh filesystem; jalankan di thread agar event loop tetap responsif.
        record = await asyncio.to_thread(
            self._logger.requested,
            request,
            provider=self._provider_name,
            started_at=started_at,
        )
        try:
            result = await self._provider.generate(request)
        except asyncio.TimeoutError:
            await asyncio.to_thread(
                self._logger.complete_failure,
                record.call_id,
                error_category=LlmErrorCode.TIMEOUT.value,
                latency_ms=self._elapsed_ms(started_monotonic),
                unknown_outcome=True,
            )
            return LlmError.from_code(LlmErrorCode.TIMEOUT, "Provider call timed out")
        except Exception:
            # Discard exception text: it may contain provider payload or secrets.
            await asyncio.to_thread(
                self._logger.complete_failure,
                record.call_id,
                error_category="UNEXPECTED_EXCEPTION",
                latency_ms=self._elapsed_ms(started_monotonic),
                unknown_outcome=True,
            )
            return LlmError.from_code(
                LlmErrorCode.UNKNOWN,
                "Provider call outcome is unknown",
            )

        latency_ms = self._elapsed_ms(started_monotonic)
        if isinstance(result, LlmResponse):
            await asyncio.to_thread(
                self._logger.complete_success,
                record.call_id,
                output_hash=result.output_hash,
                latency_ms=max(latency_ms, result.latency_ms),
            )
            return result

        unknown = result.code in {LlmErrorCode.UNKNOWN, LlmErrorCode.TIMEOUT}
        await asyncio.to_thread(
            self._logger.complete_failure,
            record.call_id,
            error_category=result.code.value,
            latency_ms=latency_ms,
            unknown_outcome=unknown,
        )
        return result

    @staticmethod
    def _elapsed_ms(started_monotonic: float) -> int:
        """Menghitung waktu eksekusi panggilan LLM dalam milidetik."""
        return max(0, int((time.monotonic() - started_monotonic) * 1000))


__all__ = [
    "LlmCallLogger",
    "LoggedReportGenerationPort",
    "REDACTED_VALUE",
    "REDACTION_VERSION",
    "redact_metadata",
]
