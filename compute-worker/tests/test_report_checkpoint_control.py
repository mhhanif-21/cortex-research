"""Regression tests for S5A-T09 checkpoint and owner control semantics."""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from compute_worker.domain.report_checkpoint import (
    CheckpointCorruptError,
    CheckpointMissingError,
    CheckpointVersionMismatchError,
    InMemoryCheckpointStore,
    ReportRunState,
    CHECKPOINT_SCHEMA_VERSION,
)
from compute_worker.domain.report_run import ReportRunStatus
from compute_worker.integration.filesystem_checkpoint_store import FilesystemCheckpointStore
from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore
from compute_worker.service.report_checkpoint_control import (
    CheckpointControlError,
    CheckpointControlService,
    ConfirmationRequiredError,
)


NOW = datetime(2026, 8, 16, 10, 0, tzinfo=timezone.utc)


def make_state(*, current="1_plan", next_node="2a_search") -> ReportRunState:
    state = ReportRunState(
        state_schema_version=CHECKPOINT_SCHEMA_VERSION,
        run_id=uuid4(),
        job_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        paper_revision_id="arxiv:2502.07071v3",
        current_node=current,
        next_node=next_node,
        lifecycle_status=ReportRunStatus.ACTIVE,
        attempt=1,
        checkpoint_seq=4,
        checkpoint_hash="",
        budget_hard_call_cap=30,
        budget_llm_calls_actual=4,
        budget_repair_remaining=3,
        budget_deadline_at=NOW + timedelta(minutes=30),
        created_at=NOW,
        updated_at=NOW,
        source_ref="private://sources/paper/provenance/hash.json",
        input_ref="private://runs/input.json",
        output_ref="private://runs/output.json",
        input_hash="sha256:" + "1" * 64,
        output_hash="sha256:" + "2" * 64,
        prompt_id="report.plan_and_extract",
        prompt_version="v0",
        prompt_hash="sha256:" + "3" * 64,
        schema_id="research-plan-output",
        schema_version="1.0",
        model_version="gemini-test",
        validation_status="passed",
        evidence_refs=("source-span-001",),
        call_ids=(uuid4(),),
    )
    state.checkpoint_hash = state.compute_own_hash()
    return state


@pytest.mark.asyncio
async def test_resume_uses_next_node_and_does_not_mutate_checkpoint():
    store = InMemoryCheckpointStore()
    state = make_state(current="1_plan", next_node="2a_search")
    ref = await store.save(state)

    plan = await CheckpointControlService(store).resume(ref)

    assert plan.status == "ready"
    assert plan.current_node == "1_plan"
    assert plan.next_node == "2a_search"
    assert (await store.load(ref)).checkpoint_hash == state.checkpoint_hash


@pytest.mark.asyncio
async def test_missing_checkpoint_fails_closed():
    with pytest.raises(CheckpointMissingError):
        await CheckpointControlService(InMemoryCheckpointStore()).resume("memory://missing/1")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "current,next_node",
    [("not-a-node", "2a_search"), ("1_plan", "not-a-node")],
)
async def test_unknown_checkpoint_node_fails_closed(current, next_node):
    store = InMemoryCheckpointStore()
    ref = await store.save(make_state(current=current, next_node=next_node))

    with pytest.raises(CheckpointControlError):
        await CheckpointControlService(store).resume(ref)


@pytest.mark.asyncio
async def test_corrupt_hash_fails_closed():
    store = InMemoryCheckpointStore()
    state = make_state()
    ref = await store.save(state)
    store._store[ref]["current_node"] = "3_write"

    with pytest.raises(CheckpointCorruptError):
        await CheckpointControlService(store).resume(ref)


@pytest.mark.asyncio
async def test_scope_mismatch_fails_closed():
    store = InMemoryCheckpointStore()
    state = make_state()
    ref = await store.save(state)

    with pytest.raises(CheckpointControlError):
        await CheckpointControlService(store).resume(ref, expected_job_id=uuid4())


@pytest.mark.asyncio
async def test_restart_requires_confirmation_and_creates_parent_branch():
    store = InMemoryCheckpointStore()
    state = make_state()
    ref = await store.save(state)
    service = CheckpointControlService(store)

    with pytest.raises(ConfirmationRequiredError):
        await service.restart_report(ref)

    plan = await service.restart_report(ref, confirmed=True)
    branched = await store.load(plan.checkpoint_ref)

    assert plan.status == "created"
    assert plan.original_run_id == state.run_id
    assert branched.run_id != state.run_id
    assert branched.parent_run_id == state.run_id
    assert branched.rerun_from_state is None
    assert branched.current_node == "0a_preflight"
    assert branched.next_node == "0a_preflight"
    assert (await store.load(ref)).run_id == state.run_id


@pytest.mark.asyncio
async def test_rerun_state_creates_new_lineage_and_resets_downstream_output():
    store = InMemoryCheckpointStore()
    state = make_state(current="2a_search", next_node="2b_filter")
    ref = await store.save(state)

    plan = await CheckpointControlService(store).rerun_state(
        ref, "2a_search", confirmed=True
    )
    branched = await store.load(plan.checkpoint_ref)

    assert branched.run_id != state.run_id
    assert plan.original_run_id == state.run_id
    assert branched.parent_run_id == state.run_id
    assert branched.rerun_from_state == "2a_search"
    assert branched.current_node == "1_plan"
    assert branched.next_node == "2a_search"
    assert branched.output_ref is None
    assert branched.input_hash is None
    assert branched.prompt_id is None
    assert branched.evidence_refs == ()
    assert branched.call_ids == ()
    assert branched.parent_call_id == state.call_ids[-1]


@pytest.mark.asyncio
async def test_terminal_checkpoint_is_immutable_and_cannot_be_rerun():
    store = InMemoryCheckpointStore()
    terminal = make_state(current="5_signal", next_node=None)
    terminal.lifecycle_status = ReportRunStatus.SUCCEEDED
    terminal.checkpoint_hash = terminal.compute_own_hash()
    ref = await store.save(terminal)
    service = CheckpointControlService(store)

    plan = await service.resume(ref)
    assert plan.status == "terminal_immutable"
    with pytest.raises(CheckpointControlError):
        await service.rerun_state(ref, "5_signal", confirmed=True)


@pytest.mark.asyncio
async def test_show_returns_metadata_without_payload_content():
    store = InMemoryCheckpointStore()
    ref = await store.save(make_state())

    metadata = await CheckpointControlService(store).show(ref, "show-output")

    assert metadata["output_hash"].startswith("sha256:")
    assert metadata["output_ref"].startswith("private://")
    assert metadata["source_ref"].startswith("private://")
    assert metadata["evidence_refs"] == ["source-span-001"]
    assert "markdown_content" not in metadata
    assert "paper_text" not in metadata


@pytest.mark.asyncio
async def test_filesystem_checkpoint_survives_store_recreation(tmp_path):
    artifact_store = FilesystemPrivateArtifactStore(tmp_path)
    first = FilesystemCheckpointStore(tmp_path, artifact_store)
    state = make_state()
    ref = await first.save(state)

    second = FilesystemCheckpointStore(tmp_path, FilesystemPrivateArtifactStore(tmp_path))
    loaded = await second.load_active(state.job_id)

    assert loaded is not None
    assert loaded.run_id == state.run_id
    assert ref == (await second.save(loaded))


@pytest.mark.asyncio
async def test_filesystem_store_rejects_traversal_reference(tmp_path):
    store = FilesystemCheckpointStore(tmp_path, FilesystemPrivateArtifactStore(tmp_path))

    with pytest.raises(CheckpointMissingError):
        await store.load("private://../escape.json")


@pytest.mark.asyncio
async def test_filesystem_store_preserves_schema_mismatch_and_private_atomic_pointer(tmp_path):
    artifact_store = FilesystemPrivateArtifactStore(tmp_path)
    store = FilesystemCheckpointStore(tmp_path, artifact_store)
    state = make_state()
    ref = await store.save(state)

    raw = json.loads(artifact_store.read(ref).decode("utf-8"))
    raw["state_schema_version"] = "99.0"
    bad_ref = artifact_store.put_immutable(
        key="checkpoints/schema-mismatch.json",
        payload=json.dumps(raw, sort_keys=True).encode("utf-8"),
        content_type="application/json",
        metadata={"artifact_kind": "report_checkpoint"},
    ).ref

    with pytest.raises(CheckpointVersionMismatchError):
        await store.load(bad_ref)

    pointer_path = tmp_path / "checkpoint-pointers" / f"{state.job_id}.json"
    assert json.loads(pointer_path.read_text(encoding="utf-8"))["ref"] == ref
    assert os.stat(tmp_path).st_mode & 0o777 == 0o700
    assert os.stat(pointer_path).st_mode & 0o777 == 0o600
    assert not list(pointer_path.parent.glob(".checkpoint-*"))


@pytest.mark.asyncio
async def test_filesystem_store_concurrent_saves_leave_one_valid_active_pointer(tmp_path):
    artifact_store = FilesystemPrivateArtifactStore(tmp_path)
    store = FilesystemCheckpointStore(tmp_path, artifact_store)
    base = make_state()
    states = []
    for sequence in range(5, 10):
        state = replace(
            base,
            checkpoint_seq=sequence,
            updated_at=NOW + timedelta(seconds=sequence),
            checkpoint_hash="",
        )
        state.checkpoint_hash = state.compute_own_hash()
        states.append(state)

    async def save_in_thread(state: ReportRunState) -> str:
        return await asyncio.to_thread(lambda: asyncio.run(store.save(state)))

    refs = await asyncio.gather(*(save_in_thread(state) for state in states))
    active = await store.load_active(base.job_id)

    assert active.checkpoint_hash == active.compute_own_hash()
    assert active.checkpoint_seq in range(5, 10)
    assert refs
