"""Mixin eksekusi orkestrasi state graph report."""

from __future__ import annotations
import json
from datetime import datetime
from typing import Optional, Sequence, Type
from uuid import UUID, uuid4

from pydantic import BaseModel, ValidationError

from contracts.report_schemas import (
    CompressedSignalOutput,
    EvidenceReference,
    ReportDraftOutput,
    ReportQualityOutput,
)
from contracts.report_workflow import (
    ResearchPlanOutput,
    SearchKeywordOutput,
)
from compute_worker.domain.llm_lineage import LlmCallStatus, ValidationStatus
from compute_worker.domain.llm_port import (
    LlmCallContext,
    LlmError,
    LlmRequest,
)
from compute_worker.service.report_source_resolver import (
    ComparatorSource,
    ReportSourceBundle,
)
from compute_worker.service.report_state_graph_parsing import _apply_content_quality_gate
from compute_worker.service.report_state_graph_states import _ReportStateGraphStatesMixin
from compute_worker.service.report_state_graph_types import (
    HARD_CALL_CAP,
    MAX_REPAIR_CYCLES,
    ReportGraphResult,
    StateEvent,
    _GraphState,
)


class _ReportStateGraphExecuteMixin(_ReportStateGraphStatesMixin):
    """Menjalankan seluruh state report melalui satu port lineage-aware."""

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
        """Menjalankan graph laporan dengan checkpoint, budget dan penanganan kegagalan per tahap."""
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

        async def call_state(
            state_key: str,
            schema_id: str,
            schema_type: Type[BaseModel],
            content: str,
            *,
            comparator: Optional[ComparatorSource] = None,
        ) -> tuple[Optional[BaseModel], Optional[tuple[str, str]]]:
            """Menggabungkan state panggilan provider terbaru ke snapshot run graph."""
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
                await self._record_checkpoint(
                    state_key=state_key,
                    request=request,
                    response=response,
                    call_id=call_id,
                    evidence=parsed_evidence_ids,
                    run_id=run_id,
                    job_id=job_id,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    attempt=attempt,
                    call_count=call_count,
                    lineage_call_ids=lineage_call_ids,
                    deadline_at=deadline_at,
                    source=source,
                    source_ref=source_ref,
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

        comparator_available, failure = await self._run_candidate_stages(
            state=state,
            events=events,
            candidate_ids=candidate_ids,
            candidate_sources=candidate_sources,
            call_state=call_state,
            current_call_count=lambda: call_count,
        )
        if failure:
            return self._failed(call_count, events, failure)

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
        state.quality = _apply_content_quality_gate(  # type: ignore[arg-type]
            state.report, result, comparator_available
        )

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
            state.quality = _apply_content_quality_gate(  # type: ignore[arg-type]
                state.report, result, comparator_available
            )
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
