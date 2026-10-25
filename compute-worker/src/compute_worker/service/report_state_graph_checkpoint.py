"""Mixin checkpoint, event, dan validasi untuk report state graph."""

from __future__ import annotations

from datetime import datetime, timedelta
import inspect
from typing import Any, Optional, Sequence
from uuid import UUID

from compute_worker.domain.llm_lineage import ValidationStatus
from compute_worker.domain.llm_port import (
    LlmRequest,
    LlmResponse,
)
from compute_worker.domain.private_artifact import PrivateArtifactError
from compute_worker.domain.report_checkpoint import CHECKPOINT_SCHEMA_VERSION, ReportRunState
from compute_worker.domain.report_run import ReportRunStatus
from compute_worker.service.report_source_resolver import ReportSourceBundle
from compute_worker.service.report_state_graph_types import (
    HARD_CALL_CAP,
    MAX_REPAIR_CYCLES,
    ReportGraphResult,
    StateEvent,
)


class _ReportStateGraphCheckpointMixin:
    """Pencatatan checkpoint, lineage event, dan hasil kegagalan graph."""

    async def _record_checkpoint(
        self,
        *,
        state_key: str,
        request: LlmRequest,
        response: LlmResponse,
        call_id: UUID,
        evidence: Sequence[str],
        run_id: UUID,
        job_id: UUID,
        tenant_id: UUID,
        user_id: UUID,
        attempt: int,
        call_count: int,
        lineage_call_ids: Sequence[UUID],
        deadline_at: Optional[datetime],
        source: Optional[ReportSourceBundle],
        source_ref: Optional[str],
    ) -> None:
        """Menyimpan state graph pada checkpoint setelah tahap yang berhasil selesai."""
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
        input_ref, output_ref = self._persist_checkpoint_artifacts(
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
        self,
        *,
        request: LlmRequest,
        response: LlmResponse,
        state_key: str,
        call_id: UUID,
        input_hash: str,
        output_hash: str,
    ) -> tuple[str, str]:
        """Menyimpan artefak tahap yang dirujuk checkpoint sebelum pointer diperbarui."""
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

    def _record_validation(
        self,
        call_id: UUID,
        status: ValidationStatus,
        finding_codes: Sequence[str],
        evidence_refs: Sequence[str],
    ) -> None:
        """Mencatat hasil validasi tahap pada state graph untuk lineage dan quality gate."""
        if self._validation_recorder is not None:
            self._validation_recorder(
                call_id,
                status=status,
                finding_codes=tuple(finding_codes),
                evidence_refs=tuple(evidence_refs),
            )

    @staticmethod
    def _append_event(
        events: list[StateEvent], prompt: Any, state: str, schema_id: str, call_count: int,
        *, next_action: str, error_code: Optional[str] = None, schema_valid: bool = False,
        latency_ms: Optional[int] = None, validation_status: str = ValidationStatus.NOT_RUN.value,
        validation_finding_codes: Sequence[str] = (), evidence_refs: Sequence[str] = (), retry_number: int = 0,
    ) -> None:
        """Menambahkan event transisi tahap pada histori run laporan."""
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
        """Membentuk hasil graph gagal dengan state, budget dan lineage terakhir."""
        code, reason = failure
        retryable = {"TIMEOUT", "RATE_LIMITED", "UPSTREAM_5XX", "DEADLINE_EXCEEDED"}
        return ReportGraphResult(
            status="FAILED_RETRYABLE" if code in retryable else "FAILED",
            call_count=call_count, events=tuple(events), failure_code=code, failure_reason=reason,
        )
