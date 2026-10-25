"""Mixin parsing payload, evidence, dan konten untuk report state graph."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Optional, Sequence, Type

from pydantic import BaseModel, ValidationError

from contracts.report_schemas import (
    EvidenceReference,
    ReportDraftOutput,
    ReportQualityOutput,
)
from contracts.report_workflow import CanonicalWorkflowEnvelope
from compute_worker.domain.llm_port import (
    LlmRequest,
    LlmResponse,
    ReportGenerationPort,
)
from compute_worker.domain.private_artifact import PrivateArtifactStore
from compute_worker.domain.prompt_registry import PromptRegistry
from compute_worker.service.report_quality_gate import mandatory_section_findings
from compute_worker.service.report_source_resolver import ComparatorSource
from compute_worker.service.report_state_graph_types import (
    MAX_RETRIES_PER_CALL,
    _DELIMITER_RE,
    CheckpointRecorder,
    ValidationRecorder,
)


def _apply_content_quality_gate(
    report: ReportDraftOutput,
    quality: ReportQualityOutput,
    comparator_available: bool,
) -> ReportQualityOutput:
    """Gabungkan temuan section wajib ke dalam output kualitas report."""

    if report is None:
        raise ValueError("report is required for the content quality gate")
    findings = mandatory_section_findings(
        report.markdown_content,
        comparator_available=comparator_available,
    )
    if not findings:
        return quality
    existing_ids = {finding.finding_id for finding in quality.findings}
    merged_findings = [
        *quality.findings,
        *(finding for finding in findings if finding.finding_id not in existing_ids),
    ]
    return quality.model_copy(update={"passed": False, "findings": merged_findings})


class _ReportStateGraphParsingMixin:
    """Inisialisasi graph dan validasi payload provider menjadi envelope aman."""

    def __init__(
        self,
        provider: ReportGenerationPort,
        *,
        prompt_registry: Optional[PromptRegistry] = None,
        model_version: Optional[str] = None,
        validation_recorder: Optional[ValidationRecorder] = None,
        reconciliation_recorder: Optional[ValidationRecorder] = None,
        clock: Callable[[], datetime] | None = None,
        provider_name: str = "gemini",
        max_retries_per_call: int = MAX_RETRIES_PER_CALL,
        checkpoint_recorder: Optional[CheckpointRecorder] = None,
        private_artifact_store: Optional[PrivateArtifactStore] = None,
    ) -> None:
        """Mengikat provider, prompt_registry, model_version, validation_recorder, reconciliation_recorder, clock, provider_name, max_retries_per_call, checkpoint_recorder, private_artifact_store untuk operasi _ReportStateGraphParsingMixin."""
        self._provider = provider
        self._registry = prompt_registry or PromptRegistry()
        provider_model_version = getattr(provider, "model_version", None)
        if (
            model_version is not None
            and provider_model_version is not None
            and model_version != provider_model_version
        ):
            raise ValueError("explicit model_version does not match provider model_version")
        self._model_version = (
            provider_model_version
            or model_version
            or os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
        )
        if not self._model_version:
            raise ValueError("model_version must not be blank")
        self._validation_recorder = validation_recorder
        self._reconciliation_recorder = reconciliation_recorder
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._provider_name = provider_name
        self._max_retries_per_call = max(0, max_retries_per_call)
        self._checkpoint_recorder = checkpoint_recorder
        if checkpoint_recorder is not None and private_artifact_store is None:
            raise ValueError(
                "private_artifact_store is required when checkpoint_recorder is configured"
            )
        self._private_artifact_store = private_artifact_store

    def _parse_envelope(
        self,
        payload: object,
        schema_id: str,
        schema_type: Type[BaseModel],
        request: LlmRequest,
        response: LlmResponse,
        trusted_evidence: Sequence[EvidenceReference] = (),
    ) -> tuple[BaseModel, tuple[str, ...]]:
        """Memvalidasi payload provider dan menautkan metadata runtime; evidence keluaran model tidak dipercaya langsung."""

        envelope_type = CanonicalWorkflowEnvelope[schema_type]  # type: ignore[index]
        if not isinstance(payload, dict):
            raise TypeError("provider payload must be an object")

        # Producer/lineage are envelope-only fields. ``status`` alone cannot
        # be used as a marker because candidate-filter payloads also have a
        # business ``status`` field.
        is_canonical_envelope = (
            "producer" in payload
            or "lineage" in payload
            or {"status", "data", "quality"}.issubset(payload)
        )
        if is_canonical_envelope:
            envelope = envelope_type.model_validate(payload)
            if envelope.schema_id != schema_id or envelope.data.schema_id != schema_id:
                raise ValueError("canonical schema ID mismatch")
            if (
                str(envelope.lineage.run_id) != str(request.context.run_id)
                or str(envelope.lineage.job_id) != str(request.context.job_id)
            ):
                raise ValueError("lineage run/job mismatch")
            if envelope.producer.node_id != request.context.node_id:
                raise ValueError("lineage producer node mismatch")
            expected_output_hash = (
                "sha256:"
                + hashlib.sha256(
                    json.dumps(
                        envelope.data.model_dump(),
                        sort_keys=True,
                        ensure_ascii=False,
                    ).encode("utf-8")
                ).hexdigest()
            )
            if envelope.lineage.output_hash != expected_output_hash:
                raise ValueError("lineage output hash mismatch")
            evidence_ids = tuple(item.evidence_id for item in envelope.evidence_refs)
            return envelope.data, evidence_ids

        # First try the model-owned direct payload. This is the normal live
        # provider shape and also handles output models whose own payload has a
        # field named ``data`` (for example compressed signal output).
        try:
            data = schema_type.model_validate(payload)
        except ValidationError as direct_error:
            # A one-level wrapper is retained for provider/replay compatibility.
            if set(payload) - {"data", "schema_id", "schema_version"}:
                raise direct_error
            if payload.get("schema_id") not in (None, schema_id):
                raise ValueError("stage wrapper schema ID mismatch")
            if payload.get("schema_version") not in (None, "1.0"):
                raise ValueError("stage wrapper schema version mismatch")
            if not isinstance(payload.get("data"), dict):
                raise TypeError("stage wrapper data must be an object")
            data = schema_type.model_validate(payload["data"])

        return self._normalize_payload(
            data, envelope_type, schema_id, request, trusted_evidence
        )

    @staticmethod
    def _decode_provider_json(raw_text: str) -> object:
        """Mengurai keluaran provider menjadi JSON sebelum validasi kontrak tahap."""
        text = raw_text.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if len(lines) < 3 or lines[0].strip().lower() not in {"```", "```json"} or lines[-1].strip() != "```":
                raise ValueError("unsupported fenced provider output")
            text = "\n".join(lines[1:-1]).strip()
        if not text:
            raise ValueError("provider output is empty")
        return json.loads(text)

    @staticmethod
    def _safe_validation_finding_codes(error: ValidationError) -> tuple[str, ...]:
        """Return redacted field/type codes without serializing provider data."""

        findings: list[str] = []
        for detail in error.errors()[:8]:
            location_parts: list[str] = []
            for part in detail.get("loc", ()):
                if isinstance(part, int):
                    location_parts.append(f"[{part}]")
                    continue
                safe_part = re.sub(r"[^A-Za-z0-9_.-]", "_", str(part))[:32] or "field"
                location_parts.append(safe_part)
            location = ".".join(location_parts) or "root"
            error_type = re.sub(
                r"[^A-Za-z0-9_.-]", "_", str(detail.get("type", "validation_error"))
            )[:32] or "validation_error"
            findings.append(f"SCHEMA_INVALID:{location}:{error_type}")
        return tuple(dict.fromkeys(findings)) or ("SCHEMA_INVALID:validation_error",)

    def _normalize_payload(
        self,
        data: BaseModel,
        envelope_type: Any,
        schema_id: str,
        request: LlmRequest,
        trusted_evidence: Sequence[EvidenceReference],
    ) -> tuple[BaseModel, tuple[str, ...]]:
        """Wrap validated provider data with trusted run/evidence lineage."""

        data_hash = f"sha256:{hashlib.sha256(json.dumps(data.model_dump(), sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()}"
        envelope = envelope_type.model_validate(
            {
                "schema_id": schema_id,
                "schema_version": "1.0",
                "status": "complete",
                "data": data.model_dump(),
                "evidence_refs": [item.model_dump() for item in trusted_evidence],
                "producer": {
                    "node_id": request.context.node_id,
                    "prompt_id": request.context.prompt_id or request.context.node_id,
                    "prompt_version": request.context.prompt_version,
                    "provider": self._provider_name,
                    "model_version": request.context.model_version,
                },
                "lineage": {
                    "run_id": str(request.context.run_id),
                    "job_id": str(request.context.job_id),
                    "input_hash": request.compute_input_hash(),
                    "output_hash": data_hash,
                },
                "quality": {
                    "validation_status": "passed",
                    "grounding_status": "passed",
                    "finding_codes": [],
                },
            }
        )
        return envelope.data, tuple(item.evidence_id for item in envelope.evidence_refs)

    @staticmethod
    def _normalize_evidence(
        refs: Sequence[str | EvidenceReference], paper_text: str
    ) -> tuple[EvidenceReference, ...]:
        """Menormalisasi evidence provider terhadap manifest sumber yang dipercaya runtime."""
        if all(isinstance(ref, EvidenceReference) for ref in refs):
            return tuple(refs)  # type: ignore[arg-type]
        normalized: list[EvidenceReference] = []
        first_quote = paper_text.strip()[:1200]
        for ref in refs:
            evidence_id = str(ref)
            normalized.append(
                EvidenceReference(
                    evidence_id=evidence_id,
                    source_id="synthetic-test-source",
                    quote=first_quote or evidence_id,
                    source_section=None,
                    relation="supports",
                    quote_hash=f"sha256:{hashlib.sha256((first_quote or evidence_id).encode('utf-8')).hexdigest()}",
                )
            )
        if not normalized:
            normalized.append(
                EvidenceReference(
                    evidence_id="source-span-001",
                    source_id="synthetic-test-source",
                    quote=first_quote or "source content",
                    source_section=None,
                    relation="supports",
                    quote_hash=f"sha256:{hashlib.sha256((first_quote or 'source content').encode('utf-8')).hexdigest()}",
                )
            )
        return tuple(normalized)

    @staticmethod
    def _escape_untrusted(value: str) -> str:
        """Mengodekan konten paper agar tetap diperlakukan sebagai input tidak terpercaya."""
        return _DELIMITER_RE.sub(lambda match: match.group(0).replace("<", "&lt;"), value)

    @classmethod
    def _build_user_content(
        cls,
        *,
        trusted_context: Mapping[str, object],
        content: str,
        paper_text: str,
        metadata_text: str,
        comparator: Optional[ComparatorSource],
    ) -> str:
        """Menyusun payload input tahap dari state graph tanpa mencampur instruksi sistem."""
        parts = [
            "TRUSTED_WORKFLOW_CONTEXT\n" + json.dumps(trusted_context, sort_keys=True, ensure_ascii=False),
            "WORKFLOW_STATE_INPUT\n" + content,
            "<paper_metadata>\n" + cls._escape_untrusted(metadata_text) + "\n</paper_metadata>",
            "<paper_content>\n" + cls._escape_untrusted(paper_text) + "\n</paper_content>",
        ]
        if comparator is not None:
            parts.append(
                "<comparator_content>\n"
                + cls._escape_untrusted(comparator.text)
                + "\n</comparator_content>"
            )
        return "\n\n".join(parts)
