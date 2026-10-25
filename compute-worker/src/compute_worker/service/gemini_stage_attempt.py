"""Eksekusi satu panggilan Gemini tanpa keputusan urutan fallback atau reservasi budget."""

import asyncio
import json
import time
from typing import Mapping

from pydantic import ValidationError

from contracts.report_pipeline_v2 import ProviderAttemptArtifact
from compute_worker.service.gemini_stage_client_helpers import _GeminiStageFallbackClientHelpersMixin
from compute_worker.service.gemini_stage_fallback_types import (
    LOGGER, GeminiApprovalError, GeminiCredentialError, GeminiInputTooLargeError,
    GeminiStageCancelledError, _hash_body,
)
from compute_worker.service.gemini_stage_normalization import (
    _normalize_section_bodies, _normalize_structure_plan,
)

_STAGE_DEFAULTS = {
    "1a_content_plan": ("research-content-plan", "2.0"),
    "1b_structure_plan": ("research-structure-plan", "2.0"),
    "3_write": ("report-section-bodies", "2.0"),
    "4_evaluate": ("research-report-quality", "2.0"),
    "4b_repair": ("report-section-bodies", "2.0"),
    "5_signal": ("research-compressed-signal", "2.0"),
    "daily_ranking": ("daily-ranking", "1.0"),
    "inactivity_final_selection": ("inactivity-final-selection", "1.0"),
}


class GeminiStageAttemptMixin(_GeminiStageFallbackClientHelpersMixin):
    """Memisahkan transport, decode dan validasi satu model dari kebijakan fallback."""

    async def _invoke_model(self, *, stage, model, request_payload, validator, timeout_seconds, request_number):
        """Mengembalikan payload dan satu artefak attempt tanpa mengirim panggilan tambahan."""
        started = time.monotonic()
        metadata = dict(stage=stage, model=model, request_number=request_number, timeout_seconds=timeout_seconds)
        try:
            response = await asyncio.wait_for(
                self._transport(model, request_payload, timeout_seconds), timeout=timeout_seconds,
            )
        except asyncio.CancelledError as exc:
            attempt = self._failure_attempt(**metadata, latency_ms=self._latency_ms(started), failure_kind="cancelled", schema_result="not_attempted")
            raise GeminiStageCancelledError((attempt,)) from exc
        except TimeoutError:
            return None, self._failure_attempt(**metadata, latency_ms=self._latency_ms(started), failure_kind="timeout", schema_result="not_attempted")
        except (GeminiCredentialError, GeminiApprovalError, GeminiInputTooLargeError) as exc:
            return None, self._failure_attempt(**metadata, latency_ms=self._latency_ms(started), failure_kind=self._exception_failure_kind(exc), schema_result="not_attempted")
        except Exception:
            return None, self._failure_attempt(**metadata, latency_ms=self._latency_ms(started), failure_kind="network_error", schema_result="not_attempted")

        metadata["latency_ms"] = self._latency_ms(started)
        classified = self._classify_http_response(**metadata, response=response)
        if classified is not None:
            return None, classified
        body = response.body
        output_hash = _hash_body(body)
        cleaned = body.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        try:
            decoded = json.loads(cleaned)
        except (TypeError, ValueError):
            return None, self._failure_attempt(**metadata, failure_kind="invalid_json", schema_result="invalid_json", output_hash=output_hash)
        if not isinstance(decoded, Mapping):
            return None, self._failure_attempt(**metadata, failure_kind="schema_invalid", schema_result="schema_invalid", output_hash=output_hash)
        try:
            payload = validator(_normalize_payload(stage, dict(decoded), request_payload))
        except (ValidationError, TypeError, ValueError):
            # Detail validasi dapat memuat isi model; log hanya kategori aman.
            LOGGER.warning("Stage %s model %s output validation failed", stage, model)
            return None, self._failure_attempt(**metadata, failure_kind="schema_invalid", schema_result="schema_invalid", output_hash=output_hash)
        return payload, ProviderAttemptArtifact(**metadata, status="succeeded", output_hash=output_hash, schema_result="passed")


def _normalize_payload(stage, decoded: dict, request_payload: Mapping) -> dict:
    """Menerapkan normalisasi kompatibel pada payload setelah JSON tervalidasi."""
    if stage in _STAGE_DEFAULTS:
        schema_id, version = _STAGE_DEFAULTS[stage]
        if not decoded.get("schema_id"):
            decoded["schema_id"] = schema_id
        if not decoded.get("schema_version"):
            decoded["schema_version"] = version
    untrusted = request_payload.get("untrusted_input")
    if stage == "1b_structure_plan":
        _normalize_structure_plan(decoded, untrusted)
    elif stage in {"3_write", "4b_repair"}:
        _normalize_section_bodies(decoded, untrusted)
    elif stage == "4_evaluate" and isinstance(untrusted, Mapping):
        if untrusted.get("materialized_hash") and not decoded.get("materialized_hash"):
            decoded["materialized_hash"] = untrusted["materialized_hash"]
    elif stage == "5_signal" and not decoded.get("evidence_refs"):
        decoded["evidence_refs"] = ["section-1"]
    return decoded
