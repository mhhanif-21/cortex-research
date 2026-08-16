"""
tests/test_report_job_handler.py
=================================
Unit test untuk ReportJobHandler dan ReportRunState (S5-T02).

Test ini bersifat pure unit (tidak butuh DB atau network).
Semua skenario sesuai task ticket S5-T02 acceptance criteria.

Referensi:
- TC-001 : fresh job inisialisasi run baru (AID-002, AC-001)
- TC-002 : resume dari checkpoint valid (AID-002, AC-001/002)
- TC-003 : checkpoint corrupt ditolak — tidak spekulatif restart (AID-002, AC-003)
- TC-004 : checkpoint terminal — tidak memutasi state (AID-002, AC-001)
"""

import asyncio
import pytest
import pytest_asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4, UUID

from compute_worker.domain.job import Job, JobOutcome, JobStatus
from compute_worker.domain.report_checkpoint import (
    CheckpointStore,
    CheckpointVersionMismatchError,
    InMemoryCheckpointStore,
    ReportRunState,
    CHECKPOINT_SCHEMA_VERSION,
)
from compute_worker.domain.report_run import (
    ReportBudget,
    ReportRun,
    ReportRunStatus,
    HARD_CALL_CAP,
    MAX_REPAIR_CYCLES,
    ATTEMPT_TIMEOUT_MINUTES,
)
from compute_worker.domain.router import JobContext
from compute_worker.service.report_job_handler import ReportJobHandler


# ---------------------------------------------------------------------------
# Fixtures helpers
# ---------------------------------------------------------------------------

def _make_job(
    payload_ref: str = None,
    attempt_count: int = 0,
    job_type: str = "generate_report",
) -> Job:
    """Buat Job entity minimal untuk test."""
    tenant_id = uuid4()
    user_id = uuid4()
    return Job(
        job_id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        job_type=job_type,
        business_key="arxiv:2401.12345v1",
        idempotency_key=None,
        payload_ref=payload_ref,
        contract_version="v1",
        status=JobStatus.RUNNING,
        priority=0,
        attempt_count=attempt_count,
        next_attempt_at=None,
        lease_owner="worker-test-01",
        lease_expires_at=datetime(2026, 8, 6, 11, 0, 0, tzinfo=timezone.utc),
        heartbeat_at=None,
        correlation_id=uuid4(),
        error_reason=None,
        created_at=datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc),
        version=1,
    )


def _make_context(job: Job) -> JobContext:
    """Buat JobContext untuk test."""
    return JobContext(
        worker_id="worker-test-01",
        correlation_id=job.correlation_id,
        deadline=datetime(2026, 8, 6, 10, 30, 0, tzinfo=timezone.utc),
    )


def _make_run(job: Job, now: datetime = None) -> ReportRun:
    """Buat ReportRun baru dari job."""
    if now is None:
        now = datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc)
    return ReportRun.create(
        run_id=uuid4(),
        job_id=job.id,
        tenant_id=job.tenant_id,
        user_id=job.user_id,
        paper_revision_id=job.business_key or f"job:{job.id}",
        attempt=job.attempt_count + 1,
        started_at=now,
        parent_run_id=None,
    )


def _make_state_for_run(
    run: ReportRun,
    current_node: str = "0a_preflight",
    next_node: str = "0b_extract",
    seq: int = 1,
    tamper_hash: bool = False,
) -> ReportRunState:
    """
    Buat ReportRunState dari ReportRun dengan hash valid.

    Args:
        tamper_hash: Jika True, hash diubah menjadi nilai salah (simulasi korupsi).
    """
    now = datetime(2026, 8, 6, 10, 5, 0, tzinfo=timezone.utc)
    state = ReportRunState(
        state_schema_version=CHECKPOINT_SCHEMA_VERSION,
        run_id=run.run_id,
        job_id=run.job_id,
        tenant_id=run.tenant_id,
        user_id=run.user_id,
        paper_revision_id=run.paper_revision_id,
        current_node=current_node,
        next_node=next_node,
        lifecycle_status=run.status,
        attempt=run.attempt,
        checkpoint_seq=seq,
        checkpoint_hash="",  # akan diisi
        budget_hard_call_cap=run.budget.hard_call_cap,
        budget_llm_calls_actual=run.budget.llm_calls_actual,
        budget_repair_remaining=run.budget.repair_remaining,
        budget_deadline_at=run.budget.deadline_at,
        created_at=run.created_at,
        updated_at=now,
        parent_run_id=run.parent_run_id,
    )
    state.checkpoint_hash = state.compute_own_hash()

    if tamper_hash:
        # Simulasi korupsi: ubah hash menjadi nilai salah
        state.checkpoint_hash = "sha256:deadbeef" + "0" * 56

    return state


# ---------------------------------------------------------------------------
# TC-001: Fresh job — inisialisasi run baru
# ---------------------------------------------------------------------------

class TestFreshRun:
    """TC-001: Job tanpa payload_ref harus membuat run baru dalam status ACTIVE."""

    @pytest.mark.asyncio
    async def test_fresh_job_returns_succeeded(self):
        """TC-001: Handler fresh run menjalankan stub graph dan mengembalikan SUCCEEDED."""
        job = _make_job(payload_ref=None)
        context = _make_context(job)
        handler = ReportJobHandler(checkpoint_store=InMemoryCheckpointStore())

        outcome = await handler.handle(job, context)

        assert outcome == JobOutcome.SUCCEEDED

    @pytest.mark.asyncio
    async def test_fresh_job_creates_checkpoint_in_store(self):
        """TC-001: Handler fresh run menyimpan minimal satu checkpoint ke store."""
        store = InMemoryCheckpointStore()
        job = _make_job(payload_ref=None)
        context = _make_context(job)
        handler = ReportJobHandler(checkpoint_store=store)

        await handler.handle(job, context)

        # Store harus tidak kosong setelah handler selesai
        assert len(store._store) > 0

    @pytest.mark.asyncio
    async def test_fresh_job_checkpoint_has_valid_hash(self):
        """TC-001: Setiap checkpoint yang disimpan harus memiliki hash yang valid."""
        store = InMemoryCheckpointStore()
        job = _make_job(payload_ref=None)
        context = _make_context(job)
        handler = ReportJobHandler(checkpoint_store=store)

        await handler.handle(job, context)

        for ref, data in store._store.items():
            loaded = await store.load(ref)
            assert loaded is not None
            assert loaded.is_hash_valid(), f"Checkpoint {ref} memiliki hash tidak valid"

    @pytest.mark.asyncio
    async def test_fresh_job_run_has_correct_scope(self):
        """TC-001: run_id, tenant_id, user_id, job_id di checkpoint harus sesuai job."""
        store = InMemoryCheckpointStore()
        job = _make_job(payload_ref=None)
        context = _make_context(job)
        handler = ReportJobHandler(checkpoint_store=store)

        await handler.handle(job, context)

        # Cek salah satu checkpoint yang disimpan
        first_ref = next(iter(store._store))
        loaded = await store.load(first_ref)
        assert loaded.job_id == job.id
        assert loaded.tenant_id == job.tenant_id
        assert loaded.user_id == job.user_id

    def test_owner_handler_requires_explicit_checkpoint_store(self):
        """T09: runtime handler must not silently fall back to in-memory storage."""
        with pytest.raises(ValueError, match="durable checkpoint store"):
            ReportJobHandler()

    @pytest.mark.asyncio
    async def test_missing_checkpoint_does_not_start_fresh_run(self):
        """T09: an unresolved payload_ref is fail-closed, not a fresh run."""
        job = _make_job(payload_ref="memory://missing/1")
        outcome = await ReportJobHandler(checkpoint_store=InMemoryCheckpointStore()).handle(
            job, _make_context(job)
        )
        assert outcome == JobOutcome.FAILED


# ---------------------------------------------------------------------------
# TC-002: Resume dari checkpoint valid
# ---------------------------------------------------------------------------

class TestCheckpointResume:
    """TC-002: Handler harus me-resume dari next_node saat checkpoint valid."""

    @pytest.mark.asyncio
    async def test_resume_valid_checkpoint_returns_succeeded(self):
        """TC-002: Resume dari checkpoint valid yang belum terminal harus selesai SUCCEEDED."""
        store = InMemoryCheckpointStore()
        job = _make_job(payload_ref=None)
        context = _make_context(job)
        run = _make_run(job)

        # Simpan checkpoint yang valid di node tengah (setelah plan, sebelum write)
        state = _make_state_for_run(run, current_node="1_plan", next_node="2a_search", seq=3)
        payload_ref = await store.save(state)

        # Buat job baru yang sudah punya payload_ref (simulasi resume setelah crash)
        job_with_ref = _make_job(payload_ref=payload_ref)
        # Paksa scope sama agar validasi pass
        object.__setattr__(job_with_ref, 'tenant_id', job.tenant_id)
        object.__setattr__(job_with_ref, 'user_id', job.user_id)

        # Update state agar job_id cocok dengan job_with_ref
        state_for_resume = _make_state_for_run(
            run=ReportRun.create(
                run_id=run.run_id,
                job_id=job_with_ref.id,
                tenant_id=job_with_ref.tenant_id,
                user_id=job_with_ref.user_id,
                paper_revision_id="arxiv:2401.12345v1",
                attempt=1,
                started_at=datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc),
            ),
            current_node="1_plan",
            next_node="2a_search",
            seq=3,
        )
        payload_ref2 = await store.save(state_for_resume)

        job_resumable = _make_job(payload_ref=payload_ref2)
        # Paksa scope cocok
        object.__setattr__(job_resumable, 'tenant_id', state_for_resume.tenant_id)
        object.__setattr__(job_resumable, 'user_id', state_for_resume.user_id)
        object.__setattr__(job_resumable, 'id', state_for_resume.job_id)

        handler = ReportJobHandler(checkpoint_store=store)
        outcome = await handler.handle(job_resumable, _make_context(job_resumable))

        assert outcome == JobOutcome.SUCCEEDED

    @pytest.mark.asyncio
    async def test_resume_checkpoint_schema_version_check(self):
        """TC-002: Checkpoint schema version harus sesuai CHECKPOINT_SCHEMA_VERSION."""
        state_data = {
            "state_schema_version": CHECKPOINT_SCHEMA_VERSION,
            "run_id": str(uuid4()),
        }
        # Schema yang tidak dikenal harus raise CheckpointVersionMismatchError
        bad_data = dict(state_data)
        bad_data["state_schema_version"] = "99.0"
        bad_data["checkpoint_hash"] = "sha256:anything"

        with pytest.raises(CheckpointVersionMismatchError):
            ReportRunState.from_dict(bad_data)


# ---------------------------------------------------------------------------
# TC-003: Checkpoint corrupt — hash mismatch
# ---------------------------------------------------------------------------

class TestCorruptCheckpoint:
    """TC-003: Checkpoint dengan hash mismatch harus ditolak tanpa spekulatif restart."""

    @pytest.mark.asyncio
    async def test_corrupt_checkpoint_returns_retryable(self):
        """TC-003: Hash mismatch → handler kembalikan RETRYABLE (bukan FAILED atau SUCCEEDED)."""
        store = InMemoryCheckpointStore()
        job = _make_job(payload_ref=None)
        run = _make_run(job)

        # Buat state yang hash-nya sengaja di-tamper (simulasi korupsi)
        corrupt_state = _make_state_for_run(run, tamper_hash=True)

        # Simpan langsung ke store (bypass save() yang pakai state asli)
        corrupt_data = corrupt_state.to_dict()
        corrupt_data["checkpoint_hash"] = corrupt_state.checkpoint_hash  # hash yang salah
        payload_ref = f"memory://{run.run_id}/999"
        store._store[payload_ref] = corrupt_data

        # Buat job yang menunjuk ke checkpoint corrupt
        corrupt_job = _make_job(payload_ref=payload_ref)
        object.__setattr__(corrupt_job, 'tenant_id', run.tenant_id)
        object.__setattr__(corrupt_job, 'user_id', run.user_id)
        object.__setattr__(corrupt_job, 'id', run.job_id)

        handler = ReportJobHandler(checkpoint_store=store)
        outcome = await handler.handle(corrupt_job, _make_context(corrupt_job))

        # Harus RETRYABLE — tidak spekulatif restart, tidak SUCCEEDED
        assert outcome == JobOutcome.RETRYABLE

    def test_corrupt_hash_detection_via_is_hash_valid(self):
        """TC-003: is_hash_valid() mengembalikan False untuk hash yang dimodifikasi."""
        now = datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc)
        run_id = uuid4()
        state = ReportRunState(
            state_schema_version=CHECKPOINT_SCHEMA_VERSION,
            run_id=run_id,
            job_id=uuid4(),
            tenant_id=uuid4(),
            user_id=uuid4(),
            paper_revision_id="arxiv:2401.12345v1",
            current_node="1_plan",
            next_node="2a_search",
            lifecycle_status=ReportRunStatus.ACTIVE,
            attempt=1,
            checkpoint_seq=2,
            checkpoint_hash="",
            budget_hard_call_cap=HARD_CALL_CAP,
            budget_llm_calls_actual=3,
            budget_repair_remaining=MAX_REPAIR_CYCLES,
            budget_deadline_at=now + timedelta(minutes=ATTEMPT_TIMEOUT_MINUTES),
            created_at=now,
            updated_at=now,
        )
        # Isi hash yang benar
        state.checkpoint_hash = state.compute_own_hash()
        assert state.is_hash_valid() is True

        # Tamper hash — harus invalid
        state.checkpoint_hash = "sha256:" + "cafebabe" * 8
        assert state.is_hash_valid() is False

    def test_hash_is_deterministic(self):
        """TC-003: Hash yang sama harus selalu dihasilkan untuk state yang sama."""
        now = datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc)
        state = ReportRunState(
            state_schema_version=CHECKPOINT_SCHEMA_VERSION,
            run_id=UUID("12345678-1234-5678-1234-567812345678"),
            job_id=UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
            tenant_id=UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"),
            user_id=UUID("cccccccc-cccc-cccc-cccc-cccccccccccc"),
            paper_revision_id="arxiv:2401.12345v1",
            current_node="1_plan",
            next_node="2a_search",
            lifecycle_status=ReportRunStatus.ACTIVE,
            attempt=1,
            checkpoint_seq=2,
            checkpoint_hash="",
            budget_hard_call_cap=30,
            budget_llm_calls_actual=3,
            budget_repair_remaining=3,
            budget_deadline_at=now + timedelta(minutes=30),
            created_at=now,
            updated_at=now,
        )
        hash1 = state.compute_own_hash()
        hash2 = state.compute_own_hash()
        assert hash1 == hash2
        assert hash1.startswith("sha256:")


# ---------------------------------------------------------------------------
# TC-004: Checkpoint sudah terminal — tidak ada mutasi
# ---------------------------------------------------------------------------

class TestTerminalCheckpoint:
    """TC-004: Run yang sudah terminal tidak boleh dimutasi oleh handler."""

    @pytest.mark.asyncio
    async def test_succeeded_checkpoint_returns_succeeded_immediately(self):
        """TC-004: Checkpoint SUCCEEDED → handler langsung kembalikan SUCCEEDED tanpa aksi."""
        store = InMemoryCheckpointStore()
        job = _make_job(payload_ref=None)
        run = _make_run(job)

        # Buat checkpoint dengan status SUCCEEDED (terminal)
        now = datetime(2026, 8, 6, 10, 30, 0, tzinfo=timezone.utc)
        run_succeeded = run._with_status(ReportRunStatus.SUCCEEDED, now)
        state = _make_state_for_run(
            run_succeeded,
            current_node="6_persist",
            next_node=None,
            seq=15,
        )
        payload_ref = await store.save(state)

        # Job yang menunjuk ke checkpoint SUCCEEDED
        succeeded_job = _make_job(payload_ref=payload_ref)
        object.__setattr__(succeeded_job, 'tenant_id', run.tenant_id)
        object.__setattr__(succeeded_job, 'user_id', run.user_id)
        object.__setattr__(succeeded_job, 'id', run.job_id)

        initial_store_count = len(store._store)
        handler = ReportJobHandler(checkpoint_store=store)
        outcome = await handler.handle(succeeded_job, _make_context(succeeded_job))

        # Harus SUCCEEDED tanpa menambah checkpoint baru
        assert outcome == JobOutcome.SUCCEEDED
        # Store tidak bertambah (tidak ada node baru yang dieksekusi)
        assert len(store._store) == initial_store_count

    @pytest.mark.asyncio
    async def test_failed_terminal_checkpoint_returns_failed_immediately(self):
        """TC-004: Checkpoint FAILED_TERMINAL → handler kembalikan FAILED tanpa aksi."""
        store = InMemoryCheckpointStore()
        job = _make_job(payload_ref=None)
        run = _make_run(job)

        now = datetime(2026, 8, 6, 10, 30, 0, tzinfo=timezone.utc)
        run_failed = run._with_status(ReportRunStatus.FAILED_TERMINAL, now)
        state = _make_state_for_run(
            run_failed,
            current_node="4_evaluate",
            next_node=None,
            seq=12,
        )
        payload_ref = await store.save(state)

        failed_job = _make_job(payload_ref=payload_ref)
        object.__setattr__(failed_job, 'tenant_id', run.tenant_id)
        object.__setattr__(failed_job, 'user_id', run.user_id)
        object.__setattr__(failed_job, 'id', run.job_id)

        initial_store_count = len(store._store)
        handler = ReportJobHandler(checkpoint_store=store)
        outcome = await handler.handle(failed_job, _make_context(failed_job))

        assert outcome == JobOutcome.FAILED
        assert len(store._store) == initial_store_count


# ---------------------------------------------------------------------------
# Test tambahan: CheckpointStore dan ReportRunState
# ---------------------------------------------------------------------------

class TestInMemoryCheckpointStore:
    """Unit test untuk InMemoryCheckpointStore."""

    @pytest.mark.asyncio
    async def test_save_and_load_roundtrip(self):
        """State yang disimpan harus bisa dimuat kembali dengan data sama."""
        store = InMemoryCheckpointStore()
        now = datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc)
        run_id = uuid4()
        job_id = uuid4()

        state = ReportRunState(
            state_schema_version=CHECKPOINT_SCHEMA_VERSION,
            run_id=run_id,
            job_id=job_id,
            tenant_id=uuid4(),
            user_id=uuid4(),
            paper_revision_id="arxiv:9999.00001v2",
            current_node="3_write",
            next_node="4_evaluate",
            lifecycle_status=ReportRunStatus.ACTIVE,
            attempt=1,
            checkpoint_seq=5,
            checkpoint_hash="",
            budget_hard_call_cap=30,
            budget_llm_calls_actual=8,
            budget_repair_remaining=3,
            budget_deadline_at=now + timedelta(minutes=30),
            created_at=now,
            updated_at=now,
        )
        state.checkpoint_hash = state.compute_own_hash()

        ref = await store.save(state)
        loaded = await store.load(ref)

        assert loaded is not None
        assert loaded.run_id == state.run_id
        assert loaded.job_id == state.job_id
        assert loaded.current_node == state.current_node
        assert loaded.checkpoint_seq == state.checkpoint_seq
        assert loaded.checkpoint_hash == state.checkpoint_hash
        assert loaded.is_hash_valid()

    @pytest.mark.asyncio
    async def test_load_nonexistent_ref_returns_none(self):
        """Load dari ref yang tidak ada harus mengembalikan None."""
        store = InMemoryCheckpointStore()
        result = await store.load("memory://nonexistent-ref/0")
        assert result is None

    @pytest.mark.asyncio
    async def test_save_multiple_checkpoints_immutable(self):
        """Save checkpoint baru tidak menimpa checkpoint lama (immutability)."""
        store = InMemoryCheckpointStore()
        now = datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc)
        run_id = uuid4()

        def make_state(seq: int, node: str) -> ReportRunState:
            s = ReportRunState(
                state_schema_version=CHECKPOINT_SCHEMA_VERSION,
                run_id=run_id,
                job_id=uuid4(),
                tenant_id=uuid4(),
                user_id=uuid4(),
                paper_revision_id="arxiv:1234.56789v1",
                current_node=node,
                next_node=None,
                lifecycle_status=ReportRunStatus.ACTIVE,
                attempt=1,
                checkpoint_seq=seq,
                checkpoint_hash="",
                budget_hard_call_cap=30,
                budget_llm_calls_actual=seq,
                budget_repair_remaining=3,
                budget_deadline_at=now + timedelta(minutes=30),
                created_at=now,
                updated_at=now,
            )
            s.checkpoint_hash = s.compute_own_hash()
            return s

        state1 = make_state(1, "1_plan")
        state2 = make_state(2, "2a_search")

        ref1 = await store.save(state1)
        ref2 = await store.save(state2)

        # Keduanya harus bisa dimuat dengan data yang benar
        loaded1 = await store.load(ref1)
        loaded2 = await store.load(ref2)

        assert loaded1.checkpoint_seq == 1
        assert loaded1.current_node == "1_plan"
        assert loaded2.checkpoint_seq == 2
        assert loaded2.current_node == "2a_search"
