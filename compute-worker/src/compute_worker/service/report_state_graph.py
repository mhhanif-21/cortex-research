"""Bounded Gemini-backed report state graph for S5A-T08."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping, Optional, Sequence, Type
from uuid import UUID, uuid4

from pydantic import BaseModel, ValidationError

from contracts.report_schemas import (
    CompressedSignalOutput,
    EvidenceReference,
    ReportDraftOutput,
    ReportQualityOutput,
)
from contracts.report_workflow import (
    CanonicalWorkflowEnvelope,
    CandidateFilterOutput,
    ResearchPlanOutput,
    SearchKeywordOutput,
    TradeoffOutput,
)
from compute_worker.domain.llm_lineage import LlmCallStatus, ValidationStatus
from compute_worker.domain.report_checkpoint import CHECKPOINT_SCHEMA_VERSION, ReportRunState
from compute_worker.domain.report_run import ReportRunStatus
from compute_worker.domain.private_artifact import PrivateArtifactError, PrivateArtifactStore
from compute_worker.domain.llm_port import (
    LlmCallContext,
    LlmError,
    LlmRequest,
    LlmResponse,
    ReportGenerationPort,
)
from compute_worker.domain.prompt_registry import PromptRegistry
from compute_worker.service.report_source_resolver import (
    ComparatorSource,
    PrivateReportSourceResolver,
    ReportSourceBundle,
    ReportSourceResolutionError,
)
from compute_worker.service.report_quality_gate import mandatory_section_findings


HARD_CALL_CAP = 30
MAX_FILTER_CALLS = 16
MAX_TRADEOFF_CALLS = 3
MAX_REPAIR_CYCLES = 3
MAX_RETRIES_PER_CALL = 1

_DELIMITER_RE = re.compile(r"</?(?:paper_content|comparator_content|paper_metadata)>", re.IGNORECASE)


@dataclass(frozen=True)
class StateEvent:
    """Safe owner-facing state metadata; never contains raw provider content."""

    state: str
    prompt_id: str
    prompt_version: str
    schema_id: str
    input_visibility: str
    output_visibility: str
    schema_valid: bool
    call_count: int
    latency_ms: Optional[int]
    next_action: str
    error_code: Optional[str] = None
    validation_status: str = ValidationStatus.NOT_RUN.value
    validation_finding_codes: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    retry_number: int = 0


@dataclass(frozen=True)
class ReportGraphResult:
    status: str
    call_count: int
    events: tuple[StateEvent, ...]
    report: Optional[ReportDraftOutput] = None
    signal: Optional[CompressedSignalOutput] = None
    failure_code: Optional[str] = None
    failure_reason: Optional[str] = None


@dataclass
class _GraphState:
    plan: Optional[ResearchPlanOutput] = None
    keywords: Optional[SearchKeywordOutput] = None
    filters: list[CandidateFilterOutput] = field(default_factory=list)
    tradeoffs: list[TradeoffOutput] = field(default_factory=list)
    report: Optional[ReportDraftOutput] = None
    quality: Optional[ReportQualityOutput] = None
    signal: Optional[CompressedSignalOutput] = None


ValidationRecorder = Callable[..., object]
CheckpointRecorder = Callable[..., object]


class ReportStateGraph:
    """Execute all report states through one bounded, lineage-aware port."""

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

    async def execute(
        self,
        *,
        run_id: UUID,
        job_id: UUID,
        tenant_id: UUID,
        user_id: UUID,
        attempt: int,
        paper_text: Optional[str] = None,
        evidence_refs: Sequence[str | EvidenceReference] = (),
        candidate_ids: Sequence[str] = (),
        source: Optional[ReportSourceBundle] = None,
        deadline_at: Optional[datetime] = None,
        source_ref: Optional[str] = None,
    ) -> ReportGraphResult:
        if source is not None:
            paper_text = source.paper_text
            evidence_refs = source.evidence_refs
            candidate_sources = source.comparators
            metadata_text = source.metadata_text
        else:
            candidate_sources = {}
            metadata_text = ""
        if not paper_text or not paper_text.strip():
            return ReportGraphResult(
                status="FAILED",
                call_count=0,
                events=(),
                failure_code="SOURCE_UNAVAILABLE",
                failure_reason="validated private source text is required",
            )

        normalized_evidence = self._normalize_evidence(evidence_refs, paper_text)
        evidence_ids = tuple(item.evidence_id for item in normalized_evidence)
        state = _GraphState()
        events: list[StateEvent] = []
        call_count = 0
        lineage_call_ids: list[UUID] = []

        async def record_checkpoint(
            *,
            state_key: str,
            request: LlmRequest,
            response: LlmResponse,
            call_id: UUID,
            evidence: Sequence[str],
        ) -> None:
            if self._checkpoint_recorder is None:
                return
            next_nodes = {
                "1_plan": "2a_search",
                "2a_search": "2b_filter",
                "2b_filter": "2c_tradeoff",
                "2c_tradeoff": "3_write",
                "3_write": "4_evaluate",
                "4_evaluate": "4b_repair",
                "4b_repair": "4_evaluate",
                "5_signal": None,
            }
            lifecycle = (
                ReportRunStatus.SUCCEEDED
                if state_key == "5_signal"
                else ReportRunStatus.ACTIVE
            )
            now = self._clock()
            input_hash = request.compute_input_hash()
            output_hash = response.output_hash
            input_ref, output_ref = _persist_checkpoint_artifacts(
                request=request,
                response=response,
                state_key=state_key,
                call_id=call_id,
                input_hash=input_hash,
                output_hash=output_hash,
            )
            checkpoint = ReportRunState(
                state_schema_version=CHECKPOINT_SCHEMA_VERSION,
                run_id=run_id,
                job_id=job_id,
                tenant_id=tenant_id,
                user_id=user_id,
                paper_revision_id=source.source_id if source is not None else f"job:{job_id}",
                current_node=state_key,
                next_node=next_nodes[state_key],
                lifecycle_status=lifecycle,
                attempt=attempt,
                checkpoint_seq=call_count,
                checkpoint_hash="",
                budget_hard_call_cap=HARD_CALL_CAP,
                budget_llm_calls_actual=call_count,
                budget_repair_remaining=MAX_REPAIR_CYCLES,
                budget_deadline_at=deadline_at or now + timedelta(minutes=30),
                created_at=now,
                updated_at=now,
                source_ref=source_ref,
                input_ref=input_ref,
                output_ref=output_ref,
                input_hash=input_hash,
                output_hash=output_hash,
                prompt_id=request.context.prompt_id or request.context.node_id,
                prompt_version=request.context.prompt_version,
                prompt_hash=request.context.prompt_hash,
                schema_id=request.schema_id,
                schema_version=request.schema_version,
                model_version=request.context.model_version,
                validation_status=ValidationStatus.PASSED.value,
                evidence_refs=tuple(evidence),
                call_ids=tuple(lineage_call_ids),
            )
            checkpoint.checkpoint_hash = checkpoint.compute_own_hash()
            result = self._checkpoint_recorder(checkpoint)
            if inspect.isawaitable(result):
                await result

        def _persist_checkpoint_artifacts(
            *,
            request: LlmRequest,
            response: LlmResponse,
            state_key: str,
            call_id: UUID,
            input_hash: str,
            output_hash: str,
        ) -> tuple[str, str]:
            if self._private_artifact_store is None:
                raise RuntimeError("private artifact store is unavailable for checkpoint persistence")

            common_metadata = {
                "run_id": str(request.context.run_id),
                "job_id": str(request.context.job_id),
                "call_id": str(call_id),
                "node_id": state_key,
                "prompt_id": request.context.prompt_id or state_key,
                "prompt_version": request.context.prompt_version,
                "schema_id": request.schema_id,
                "schema_version": request.schema_version,
                "model_version": request.context.model_version,
            }
            input_record = self._private_artifact_store.put_immutable(
                key=(
                    f"llm-inputs/{request.context.run_id}/{state_key}/"
                    f"{call_id}-{input_hash.removeprefix('sha256:')}.txt"
                ),
                payload=request.canonical_input_bytes(),
                content_type="text/plain; charset=utf-8",
                metadata={"artifact_kind": "llm_input", **common_metadata},
            )
            output_record = self._private_artifact_store.put_immutable(
                key=(
                    f"llm-outputs/{request.context.run_id}/{state_key}/"
                    f"{call_id}-{output_hash.removeprefix('sha256:')}.txt"
                ),
                payload=response.raw_text.encode("utf-8"),
                content_type="text/plain; charset=utf-8",
                metadata={"artifact_kind": "llm_output", **common_metadata},
            )
            if input_record.content_hash != input_hash or output_record.content_hash != output_hash:
                raise PrivateArtifactError("checkpoint artifact hash does not match lineage hash")
            return input_record.ref, output_record.ref

        async def call_state(
            state_key: str,
            schema_id: str,
            schema_type: Type[BaseModel],
            content: str,
            *,
            comparator: Optional[ComparatorSource] = None,
        ) -> tuple[Optional[BaseModel], Optional[tuple[str, str]]]:
            nonlocal call_count
            prompt = self._registry.get(state_key)
            retry_number = 0
            parent_call_id: Optional[UUID] = None

            while True:
                if call_count >= HARD_CALL_CAP:
                    self._append_event(
                        events, prompt, state_key, schema_id, call_count,
                        next_action="stop:call_budget_exhausted", error_code="QUOTA_EXHAUSTED",
                    )
                    return None, ("QUOTA_EXHAUSTED", "report call budget exhausted")
                if deadline_at is not None and self._clock() >= deadline_at:
                    self._append_event(
                        events, prompt, state_key, schema_id, call_count,
                        next_action="stop:deadline_exceeded", error_code="DEADLINE_EXCEEDED",
                    )
                    return None, ("DEADLINE_EXCEEDED", "report attempt deadline exceeded")

                call_id = uuid4()
                lineage_call_ids.append(call_id)
                context = LlmCallContext(
                    run_id=run_id,
                    job_id=job_id,
                    node_id=state_key,
                    call_id=call_id,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    attempt=attempt,
                    prompt_version=prompt.prompt_version,
                    model_version=self._model_version,
                    schema_version="1.0",
                    input_hash="",
                    parent_call_id=parent_call_id,
                    retry_number=retry_number,
                    deadline_at=deadline_at,
                )
                context = prompt.bind_context(context)
                user_content = self._build_user_content(
                    trusted_context={
                        "state": state_key,
                        "schema_id": schema_id,
                        "candidate_ids": list(candidate_ids),
                        "evidence_ids": list(evidence_ids),
                    },
                    content=content,
                    paper_text=paper_text,
                    metadata_text=metadata_text,
                    comparator=comparator,
                )
                request = LlmRequest(
                    system_instruction=prompt.render_system_instruction(),
                    user_content=user_content,
                    schema_id=schema_id,
                    schema_version="1.0",
                    context=context,
                )
                call_count += 1
                response = await self._provider.generate(request)
                if isinstance(response, LlmError):
                    self._record_validation(call_id, ValidationStatus.NOT_RUN, (response.code.value,), ())
                    self._append_event(
                        events, prompt, state_key, schema_id, call_count,
                        next_action=f"stop:{response.code.value}", error_code=response.code.value,
                        retry_number=retry_number,
                    )
                    if response.retryable and retry_number < self._max_retries_per_call:
                        if self._reconciliation_recorder is not None:
                            self._reconciliation_recorder(
                                call_id,
                                final_status=LlmCallStatus.FAILED,
                            )
                        parent_call_id = call_id
                        retry_number += 1
                        continue
                    return None, (response.code.value, response.message)

                try:
                    payload = self._decode_provider_json(response.raw_text)
                    parsed, parsed_evidence_ids = self._parse_envelope(
                        payload, schema_id, schema_type, request, response,
                        trusted_evidence=normalized_evidence,
                    )
                except json.JSONDecodeError:
                    finding_codes = ("JSON_INVALID",)
                    self._record_validation(call_id, ValidationStatus.FAILED, finding_codes, ())
                    self._append_event(
                        events, prompt, state_key, schema_id, call_count,
                        next_action="stop:invalid_schema", error_code="VALIDATION_ERROR",
                        latency_ms=response.latency_ms, retry_number=retry_number,
                        validation_status=ValidationStatus.FAILED.value,
                        validation_finding_codes=finding_codes,
                    )
                    return None, ("VALIDATION_ERROR", "provider output failed canonical schema validation")
                except ValidationError as error:
                    finding_codes = self._safe_validation_finding_codes(error)
                    self._record_validation(call_id, ValidationStatus.FAILED, finding_codes, ())
                    self._append_event(
                        events, prompt, state_key, schema_id, call_count,
                        next_action="stop:invalid_schema", error_code="VALIDATION_ERROR",
                        latency_ms=response.latency_ms, retry_number=retry_number,
                        validation_status=ValidationStatus.FAILED.value,
                        validation_finding_codes=finding_codes,
                    )
                    return None, ("VALIDATION_ERROR", "provider output failed canonical schema validation")
                except TypeError:
                    finding_codes = ("SCHEMA_INVALID:type",)
                    self._record_validation(call_id, ValidationStatus.FAILED, finding_codes, ())
                    self._append_event(
                        events, prompt, state_key, schema_id, call_count,
                        next_action="stop:invalid_schema", error_code="VALIDATION_ERROR",
                        latency_ms=response.latency_ms, retry_number=retry_number,
                        validation_status=ValidationStatus.FAILED.value,
                        validation_finding_codes=finding_codes,
                    )
                    return None, ("VALIDATION_ERROR", "provider output failed canonical schema validation")
                except ValueError:
                    finding_codes = ("SCHEMA_INVALID:contract_boundary",)
                    self._record_validation(call_id, ValidationStatus.FAILED, finding_codes, ())
                    self._append_event(
                        events, prompt, state_key, schema_id, call_count,
                        next_action="stop:invalid_schema", error_code="VALIDATION_ERROR",
                        latency_ms=response.latency_ms, retry_number=retry_number,
                        validation_status=ValidationStatus.FAILED.value,
                        validation_finding_codes=finding_codes,
                    )
                    return None, ("VALIDATION_ERROR", "provider output failed canonical schema validation")

                self._record_validation(
                    call_id, ValidationStatus.PASSED, (), parsed_evidence_ids
                )
                self._append_event(
                    events, prompt, state_key, schema_id, call_count,
                    next_action="continue", schema_valid=True, latency_ms=response.latency_ms,
                    validation_status=ValidationStatus.PASSED.value,
                    evidence_refs=parsed_evidence_ids, retry_number=retry_number,
                )
                await record_checkpoint(
                    state_key=state_key,
                    request=request,
                    response=response,
                    call_id=call_id,
                    evidence=parsed_evidence_ids,
                )
                return parsed, None

        result, failure = await call_state(
            "1_plan", "research-plan-output", ResearchPlanOutput,
            json.dumps({"task": "plan_and_extract"}, ensure_ascii=False),
        )
        if failure:
            return self._failed(call_count, events, failure)
        state.plan = result  # type: ignore[assignment]

        result, failure = await call_state(
            "2a_search", "search-keyword-output", SearchKeywordOutput,
            json.dumps(state.plan.model_dump(), ensure_ascii=False),
        )
        if failure:
            return self._failed(call_count, events, failure)
        state.keywords = result  # type: ignore[assignment]

        ids = tuple(candidate_ids)[:MAX_FILTER_CALLS]
        for candidate_id in ids:
            comparator = candidate_sources.get(candidate_id)
            result, failure = await call_state(
                "2b_filter", "candidate-filter-output", CandidateFilterOutput,
                json.dumps(
                    {"candidate_id": candidate_id, "keywords": state.keywords.model_dump()},
                    ensure_ascii=False,
                ),
                comparator=comparator,
            )
            if failure:
                return self._failed(call_count, events, failure)
            state.filters.append(result)  # type: ignore[arg-type]

        accepted = [item for item in state.filters if item.status == "accepted"][:MAX_TRADEOFF_CALLS]
        comparator_available = bool(accepted)

        def apply_content_quality_gate(quality: ReportQualityOutput) -> ReportQualityOutput:
            assert state.report is not None
            findings = mandatory_section_findings(
                state.report.markdown_content,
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

        if not accepted:
            prompt = self._registry.get("2c_tradeoff")
            self._append_event(
                events, prompt, "2c_tradeoff", "tradeoff-output", call_count,
                next_action="skip:no_accepted_candidates", error_code="NO_ACCEPTED_CANDIDATE",
                validation_status=ValidationStatus.PARTIAL.value,
            )
        for candidate in accepted:
            comparator = candidate_sources.get(candidate.candidate_id)
            result, failure = await call_state(
                "2c_tradeoff", "tradeoff-output", TradeoffOutput,
                json.dumps(
                    {"candidate": candidate.model_dump(), "keywords": state.keywords.model_dump()},
                    ensure_ascii=False,
                ),
                comparator=comparator,
            )
            if failure:
                return self._failed(call_count, events, failure)
            state.tradeoffs.append(result)  # type: ignore[arg-type]

        result, failure = await call_state(
            "3_write", "report-draft-output", ReportDraftOutput,
            json.dumps(
                {
                    "plan": state.plan.model_dump(),
                    "tradeoffs": [item.model_dump() for item in state.tradeoffs],
                    "evidence_refs": list(evidence_ids),
                },
                ensure_ascii=False,
            ),
        )
        if failure:
            return self._failed(call_count, events, failure)
        state.report = result  # type: ignore[assignment]

        result, failure = await call_state(
            "4_evaluate", "report-quality-output", ReportQualityOutput,
            json.dumps(state.report.model_dump(), ensure_ascii=False),
        )
        if failure:
            return self._failed(call_count, events, failure)
        state.quality = apply_content_quality_gate(result)  # type: ignore[arg-type]

        repair_cycles = 0
        if state.quality.passed:
            prompt = self._registry.get("4b_repair")
            self._append_event(
                events, prompt, "4b_repair", "report-draft-output", call_count,
                next_action="skip:quality_passed", schema_valid=True,
                validation_status=ValidationStatus.PASSED.value,
            )
        while not state.quality.passed and repair_cycles < MAX_REPAIR_CYCLES:
            repair_cycles += 1
            result, failure = await call_state(
                "4b_repair", "report-draft-output", ReportDraftOutput,
                json.dumps(
                    {"candidate": state.report.model_dump(), "findings": state.quality.model_dump(), "cycle": repair_cycles},
                    ensure_ascii=False,
                ),
            )
            if failure:
                return self._failed(call_count, events, failure)
            state.report = result  # type: ignore[assignment]
            result, failure = await call_state(
                "4_evaluate", "report-quality-output", ReportQualityOutput,
                json.dumps(state.report.model_dump(), ensure_ascii=False),
            )
            if failure:
                return self._failed(call_count, events, failure)
            state.quality = apply_content_quality_gate(result)  # type: ignore[arg-type]
        if not state.quality.passed:
            return self._failed(
                call_count, events,
                ("VALIDATION_ERROR", "quality checklist remained failed after bounded repair"),
            )

        result, failure = await call_state(
            "5_signal", "compressed-signal-output", CompressedSignalOutput,
            json.dumps(
                {"report": state.report.model_dump(), "evidence_refs": list(evidence_ids)},
                ensure_ascii=False,
            ),
        )
        if failure:
            return self._failed(call_count, events, failure)
        state.signal = result  # type: ignore[assignment]
        return ReportGraphResult(
            status="SUCCEEDED", call_count=call_count, events=tuple(events),
            report=state.report, signal=state.signal,
        )

    def _parse_envelope(
        self,
        payload: object,
        schema_id: str,
        schema_type: Type[BaseModel],
        request: LlmRequest,
        response: LlmResponse,
        trusted_evidence: Sequence[EvidenceReference] = (),
    ) -> tuple[BaseModel, tuple[str, ...]]:
        """Validate a provider payload and attach trusted runtime metadata.

        Providers may return the stage payload directly because the provider
        response schema and prompt boundary describe model-owned data only.
        A canonical envelope is still accepted for replay compatibility, but
        its lineage/evidence fields are validated instead of trusted blindly.
        """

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

    def _record_validation(
        self,
        call_id: UUID,
        status: ValidationStatus,
        finding_codes: Sequence[str],
        evidence_refs: Sequence[str],
    ) -> None:
        if self._validation_recorder is not None:
            self._validation_recorder(
                call_id,
                status=status,
                finding_codes=tuple(finding_codes),
                evidence_refs=tuple(evidence_refs),
            )

    @staticmethod
    def _normalize_evidence(
        refs: Sequence[str | EvidenceReference], paper_text: str
    ) -> tuple[EvidenceReference, ...]:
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

    @staticmethod
    def _append_event(
        events: list[StateEvent], prompt: Any, state: str, schema_id: str, call_count: int,
        *, next_action: str, error_code: Optional[str] = None, schema_valid: bool = False,
        latency_ms: Optional[int] = None, validation_status: str = ValidationStatus.NOT_RUN.value,
        validation_finding_codes: Sequence[str] = (), evidence_refs: Sequence[str] = (), retry_number: int = 0,
    ) -> None:
        events.append(
            StateEvent(
                state=state, prompt_id=prompt.prompt_id, prompt_version=prompt.prompt_version,
                schema_id=schema_id, input_visibility="private", output_visibility="private",
                schema_valid=schema_valid, call_count=call_count, latency_ms=latency_ms,
                next_action=next_action, error_code=error_code,
                validation_status=validation_status,
                validation_finding_codes=tuple(validation_finding_codes),
                evidence_refs=tuple(evidence_refs),
                retry_number=retry_number,
            )
        )

    @staticmethod
    def _failed(
        call_count: int, events: list[StateEvent], failure: tuple[str, str]
    ) -> ReportGraphResult:
        code, reason = failure
        retryable = {"TIMEOUT", "RATE_LIMITED", "UPSTREAM_5XX", "DEADLINE_EXCEEDED"}
        return ReportGraphResult(
            status="FAILED_RETRYABLE" if code in retryable else "FAILED",
            call_count=call_count, events=tuple(events), failure_code=code, failure_reason=reason,
        )


class RealReportJobHandler:
    """Job-router adapter that resolves private source input before the graph."""

    def __init__(self, graph: ReportStateGraph, source_resolver: PrivateReportSourceResolver) -> None:
        self._graph = graph
        self._source_resolver = source_resolver

    async def handle(self, job: Any, context: Any) -> Any:
        from compute_worker.domain.job import JobOutcome

        source_ref = job.business_key if str(job.business_key or "").startswith("private://") else None
        if source_ref is None and str(job.payload_ref or "").startswith("private://"):
            source_ref = job.payload_ref
        if source_ref is None:
            return JobOutcome.FAILED
        try:
            source = self._source_resolver.resolve(source_ref)
        except ReportSourceResolutionError:
            return JobOutcome.FAILED
        result = await self._graph.execute(
            run_id=context.correlation_id,
            job_id=job.id,
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            attempt=max(1, job.attempt_count),
            source=source,
            deadline_at=context.deadline,
        )
        if result.status == "SUCCEEDED":
            return JobOutcome.SUCCEEDED
        if result.status == "FAILED_RETRYABLE":
            return JobOutcome.RETRYABLE
        return JobOutcome.FAILED


__all__ = [
    "HARD_CALL_CAP", "MAX_RETRIES_PER_CALL", "RealReportJobHandler", "ReportGraphResult",
    "ReportStateGraph", "StateEvent",
]
