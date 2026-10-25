"""Semantik kontrol checkpoint untuk batas terminal owner."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID, uuid4

from compute_worker.domain.report_checkpoint import (
    CheckpointCorruptError,
    CheckpointMissingError,
    CheckpointStore,
    ReportRunState,
)
from compute_worker.domain.report_run import ReportRunStatus


CONTROL_STATES = (
    "0a_preflight",
    "0b_extract",
    "1_plan",
    "2a_search",
    "2b_filter",
    "2c_tradeoff",
    "3_write",
    "4_evaluate",
    "4b_repair",
    "5_signal",
    "6_persist",
)
_PREDECESSOR = {
    state: CONTROL_STATES[index - 1] if index else "0a_preflight"
    for index, state in enumerate(CONTROL_STATES)
}
_TERMINAL = {
    ReportRunStatus.SUCCEEDED,
    ReportRunStatus.FAILED_TERMINAL,
    ReportRunStatus.CANCELLED,
}


class CheckpointControlError(ValueError):
    """Base error for fail-closed owner control operations."""


class ConfirmationRequiredError(CheckpointControlError):
    """Raised before an operation that may consume provider quota."""


@dataclass(frozen=True)
class CheckpointControlPlan:
    """Structured directive returned to the owner command."""

    operation: str
    status: str
    checkpoint_ref: str
    original_run_id: UUID
    run_id: UUID
    job_id: UUID
    parent_run_id: Optional[UUID]
    current_node: str
    next_node: Optional[str]
    rerun_from_state: Optional[str] = None
    parent_call_id: Optional[UUID] = None


class CheckpointControlService:
    """Validate and persist resume/restart/rerun control branches."""

    def __init__(self, store: CheckpointStore) -> None:
        """Mengikat store untuk operasi CheckpointControlService."""
        self._store = store

    async def resume(
        self,
        checkpoint_ref: str,
        *,
        expected_job_id: Optional[UUID] = None,
        expected_tenant_id: Optional[UUID] = None,
        expected_user_id: Optional[UUID] = None,
    ) -> CheckpointControlPlan:
        """Melanjutkan laporan dari checkpoint dengan verifikasi kepemilikan job."""
        state = await self._load_validated(
            checkpoint_ref,
            expected_job_id=expected_job_id,
            expected_tenant_id=expected_tenant_id,
            expected_user_id=expected_user_id,
        )
        if state.lifecycle_status in _TERMINAL:
            return self._plan("resume", "terminal_immutable", checkpoint_ref, state)
        self._validate_next_node(state)
        # The existing checkpoint is authoritative. The Worker must execute
        # from next_node; no new provider call is made by this control layer.
        return self._plan("resume", "ready", checkpoint_ref, state)

    async def restart_report(
        self,
        checkpoint_ref: str,
        *,
        confirmed: bool = False,
        expected_job_id: Optional[UUID] = None,
        expected_tenant_id: Optional[UUID] = None,
        expected_user_id: Optional[UUID] = None,
    ) -> CheckpointControlPlan:
        """Memulai ulang laporan dari checkpoint dengan konfirmasi eksplisit."""
        self._require_confirmation(confirmed)
        original = await self._load_validated(
            checkpoint_ref,
            expected_job_id=expected_job_id,
            expected_tenant_id=expected_tenant_id,
            expected_user_id=expected_user_id,
        )
        branched = self._new_branch(
            original,
            current_node="0a_preflight",
            next_node="0a_preflight",
            rerun_from_state=None,
            parent_call_id=None,
        )
        new_ref = await self._store.save(branched)
        return self._plan("restart-report", "created", new_ref, branched, original_run_id=original.run_id)

    async def rerun_state(
        self,
        checkpoint_ref: str,
        state_name: str,
        *,
        confirmed: bool = False,
        expected_job_id: Optional[UUID] = None,
        expected_tenant_id: Optional[UUID] = None,
        expected_user_id: Optional[UUID] = None,
    ) -> CheckpointControlPlan:
        """Menjalankan ulang satu state checkpoint setelah konfirmasi eksplisit."""
        self._require_confirmation(confirmed)
        original = await self._load_validated(
            checkpoint_ref,
            expected_job_id=expected_job_id,
            expected_tenant_id=expected_tenant_id,
            expected_user_id=expected_user_id,
        )
        if state_name not in CONTROL_STATES:
            raise CheckpointControlError("unknown rerun state")
        self._validate_state_for_rerun(original, state_name)
        parent_call_id = original.call_ids[-1] if original.call_ids else original.parent_call_id
        branched = self._new_branch(
            original,
            current_node=_PREDECESSOR[state_name],
            next_node=state_name,
            rerun_from_state=state_name,
            parent_call_id=parent_call_id,
        )
        new_ref = await self._store.save(branched)
        return self._plan("rerun-state", "created", new_ref, branched, original_run_id=original.run_id)

    async def show(
        self,
        checkpoint_ref: str,
        operation: str,
        *,
        expected_job_id: Optional[UUID] = None,
        expected_tenant_id: Optional[UUID] = None,
        expected_user_id: Optional[UUID] = None,
    ) -> dict[str, object]:
        """Menampilkan isi checkpoint laporan untuk operasi yang diminta."""
        state = await self._load_validated(
            checkpoint_ref,
            expected_job_id=expected_job_id,
            expected_tenant_id=expected_tenant_id,
            expected_user_id=expected_user_id,
        )
        # Only structured metadata is returned. Raw input/output is private
        # artifact content and is never copied into normal terminal evidence.
        return {
            "operation": operation,
            "status": "ready",
            "checkpoint_ref": checkpoint_ref,
            "run_id": str(state.run_id),
            "job_id": str(state.job_id),
            "parent_run_id": str(state.parent_run_id) if state.parent_run_id else None,
            "current_node": state.current_node,
            "next_node": state.next_node,
            "checkpoint_seq": state.checkpoint_seq,
            "source_ref": state.source_ref,
            "input_ref": state.input_ref,
            "output_ref": state.output_ref,
            "input_hash": state.input_hash,
            "output_hash": state.output_hash,
            "prompt_id": state.prompt_id,
            "prompt_version": state.prompt_version,
            "prompt_hash": state.prompt_hash,
            "schema_id": state.schema_id,
            "schema_version": state.schema_version,
            "model_version": state.model_version,
            "validation_status": state.validation_status,
            "validation_finding_codes": list(state.validation_finding_codes),
            "evidence_refs": list(state.evidence_refs),
            "call_ids": [str(call_id) for call_id in state.call_ids],
            "parent_call_id": str(state.parent_call_id) if state.parent_call_id else None,
        }

    async def _load_validated(
        self,
        checkpoint_ref: str,
        *,
        expected_job_id: Optional[UUID] = None,
        expected_tenant_id: Optional[UUID] = None,
        expected_user_id: Optional[UUID] = None,
    ) -> ReportRunState:
        """Memuat checkpoint dan memverifikasi hash serta metadata scope run."""
        try:
            state = await self._store.load(checkpoint_ref)
        except (CheckpointMissingError, CheckpointCorruptError):
            raise
        except Exception as exc:
            raise CheckpointControlError("checkpoint cannot be loaded safely") from exc
        if state is None:
            raise CheckpointMissingError("checkpoint reference is missing")
        if not state.is_hash_valid():
            raise CheckpointCorruptError("checkpoint hash mismatch")
        if state.current_node not in CONTROL_STATES:
            raise CheckpointControlError("unknown current checkpoint node")
        if state.next_node is not None and state.next_node not in CONTROL_STATES:
            raise CheckpointControlError("unknown next checkpoint node")
        if expected_job_id and state.job_id != expected_job_id:
            raise CheckpointControlError("checkpoint job scope mismatch")
        if expected_tenant_id and state.tenant_id != expected_tenant_id:
            raise CheckpointControlError("checkpoint tenant scope mismatch")
        if expected_user_id and state.user_id != expected_user_id:
            raise CheckpointControlError("checkpoint user scope mismatch")
        return state

    @staticmethod
    def _validate_next_node(state: ReportRunState) -> None:
        """Memvalidasi node lanjutan checkpoint terhadap urutan graph yang didukung."""
        if state.next_node is None:
            raise CheckpointControlError("active checkpoint has no next_node")
        if state.next_node not in CONTROL_STATES:
            raise CheckpointControlError("unknown next checkpoint node")

    @staticmethod
    def _validate_state_for_rerun(state: ReportRunState, state_name: str) -> None:
        """Memeriksa kelayakan state checkpoint sebelum membuat cabang eksekusi ulang."""
        if state.lifecycle_status in _TERMINAL:
            raise CheckpointControlError("terminal checkpoint is immutable; use restart-report")
        if state_name == "6_persist":
            raise CheckpointControlError("persist is not an LLM rerun state")

    @staticmethod
    def _require_confirmation(confirmed: bool) -> None:
        """Menolak operasi checkpoint berisiko bila konfirmasi eksplisit belum diberikan."""
        if not confirmed:
            raise ConfirmationRequiredError("explicit confirmation is required before provider-consuming control")

    @staticmethod
    def _new_branch(
        original: ReportRunState,
        *,
        current_node: str,
        next_node: str,
        rerun_from_state: Optional[str],
        parent_call_id: Optional[UUID],
    ) -> ReportRunState:
        """Membentuk run turunan dengan lineage checkpoint dan budget yang sesuai."""
        now = datetime.now(timezone.utc)
        branched = replace(
            original,
            run_id=uuid4(),
            job_id=uuid4(),
            parent_run_id=original.run_id,
            current_node=current_node,
            next_node=next_node,
            lifecycle_status=ReportRunStatus.ACTIVE,
            attempt=original.attempt + 1,
            checkpoint_seq=0,
            checkpoint_hash="",
            budget_llm_calls_actual=0,
            budget_repair_remaining=3,
            budget_deadline_at=now + timedelta(minutes=30),
            created_at=now,
            updated_at=now,
            call_ids=(),
            parent_call_id=parent_call_id,
            rerun_from_state=rerun_from_state,
            input_ref=None,
            input_hash=None,
            output_ref=None,
            output_hash=None,
            prompt_id=None,
            prompt_version=None,
            prompt_hash=None,
            schema_id=None,
            schema_version=None,
            model_version=None,
            validation_status=None,
            validation_finding_codes=(),
            evidence_refs=(),
        )
        branched.checkpoint_hash = branched.compute_own_hash()
        return branched

    @staticmethod
    def _plan(
        operation: str,
        status: str,
        checkpoint_ref: str,
        state: ReportRunState,
        *,
        original_run_id: Optional[UUID] = None,
    ) -> CheckpointControlPlan:
        """Membangun rencana operasi checkpoint dari state dan keputusan kontrol."""
        return CheckpointControlPlan(
            operation=operation,
            status=status,
            checkpoint_ref=checkpoint_ref,
            original_run_id=original_run_id or state.run_id,
            run_id=state.run_id,
            job_id=state.job_id,
            parent_run_id=state.parent_run_id,
            current_node=state.current_node,
            next_node=state.next_node,
            rerun_from_state=state.rerun_from_state,
            parent_call_id=state.parent_call_id,
        )


__all__ = [
    "CONTROL_STATES",
    "CheckpointControlError",
    "CheckpointControlPlan",
    "CheckpointControlService",
    "ConfirmationRequiredError",
]
