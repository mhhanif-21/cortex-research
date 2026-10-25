"""Mixin helper klasifikasi dan pencatatan attempt fallback Gemini."""

from __future__ import annotations

import time

from contracts.report_pipeline_v2 import (
    PipelineStage,
    ProviderAttemptArtifact,
)

from compute_worker.service.gemini_stage_fallback_types import (
    _STOP_FINISH_REASONS,
    GeminiApprovalError,
    GeminiCredentialError,
    GeminiInputTooLargeError,
    GeminiStageError,
    GeminiStageResponse,
    _hash_body,
)


class _GeminiStageFallbackClientHelpersMixin:
    """Helper latency, klasifikasi HTTP, dan pembentukan artefak attempt."""

    @staticmethod
    def _latency_ms(started: float) -> int:
        """Menghitung latensi dalam milidetik dari clock monotonic satu panggilan provider."""
        return max(0, int((time.monotonic() - started) * 1000))

    @staticmethod
    def _exception_failure_kind(exc: GeminiStageError) -> str:
        # Specialised transport exceptions have already been caught as a
        # direct condition; this conservative mapping avoids raw exception text.
        """Mengelompokkan pengecualian transport provider ke jenis kegagalan fallback."""
        if isinstance(exc, GeminiCredentialError):
            return "credential_unavailable"
        if isinstance(exc, GeminiApprovalError):
            return "approval_denied"
        if isinstance(exc, GeminiInputTooLargeError):
            return "input_too_large"
        return "configuration_error"

    @staticmethod
    def _failure_attempt(
        *,
        stage: PipelineStage,
        model: str,
        request_number: int,
        timeout_seconds: float,
        latency_ms: int,
        failure_kind: str,
        schema_result: str,
        http_status: int | None = None,
        output_hash: str | None = None,
    ) -> ProviderAttemptArtifact:
        """Membangun metadata attempt gagal tanpa menyimpan prompt atau respons mentah."""
        fallback_eligible = failure_kind in {
            "timeout",
            "http_408",
            "http_429",
            "http_5xx",
            "invalid_json",
            "schema_invalid",
            "truncated_output",
        }
        return ProviderAttemptArtifact(
            stage=stage,
            model=model,
            request_number=request_number,
            timeout_seconds=timeout_seconds,
            status="fallback_eligible_failure" if fallback_eligible else "fatal_failure",
            failure_kind=failure_kind,
            http_status=http_status,
            latency_ms=latency_ms,
            output_hash=output_hash,
            schema_result=schema_result,
        )

    def _classify_http_response(
        self,
        *,
        stage: PipelineStage,
        model: str,
        request_number: int,
        timeout_seconds: float,
        latency_ms: int,
        response: GeminiStageResponse,
    ) -> ProviderAttemptArtifact | None:
        """Memetakan status HTTP provider ke keputusan sukses, fatal atau fallback yang diizinkan."""
        finish_reason = (response.finish_reason or "").strip().casefold()
        if response.status_code == 408:
            failure_kind = "http_408"
        elif response.status_code == 429:
            failure_kind = "http_429"
        elif 500 <= response.status_code <= 599:
            failure_kind = "http_5xx"
        elif response.status_code in (401, 403):
            failure_kind = "credential_unavailable" if response.status_code == 401 else "approval_denied"
        elif not 200 <= response.status_code <= 299:
            failure_kind = "model_unavailable" if response.status_code == 404 else "provider_http_error"
        elif finish_reason and finish_reason not in _STOP_FINISH_REASONS:
            failure_kind = "truncated_output"
        else:
            return None
        return self._failure_attempt(
            stage=stage,
            model=model,
            request_number=request_number,
            timeout_seconds=timeout_seconds,
            latency_ms=latency_ms,
            failure_kind=failure_kind,
            http_status=response.status_code,
            output_hash=_hash_body(response.body) if response.body else None,
            schema_result="truncated" if failure_kind == "truncated_output" else "not_attempted",
        )
