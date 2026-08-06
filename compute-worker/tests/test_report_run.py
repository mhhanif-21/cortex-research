"""
tests/test_report_run.py
========================
Unit test untuk domain model ReportRun (S5-T01).

Test ini bersifat pure unit (tidak butuh DB atau container).
Semua skenario sesuai task ticket S5-T01 acceptance criteria.

Referensi:
- TC-001 : consume_llm_call() mencapai cap 30 (FR-GEN-004, AC-002)
- TC-002 : call ke-31 menghasilkan BudgetExhaustedError (FR-GEN-004, AC-002)
- TC-003 : transisi pada terminal run menghasilkan InvalidStatusTransitionError (AC-003)
- TC-004 : mark_failed_retryable() saat attempt=1 → status FAILED_RETRYABLE (FR-GEN-010, AC-001)
"""

import pytest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from compute_worker.domain.report_run import (
    ReportRun,
    ReportBudget,
    ReportRunStatus,
    BudgetExhaustedError,
    InvalidStatusTransitionError,
    HARD_CALL_CAP,
    MAX_REPAIR_CYCLES,
    ATTEMPT_TIMEOUT_MINUTES,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_run(
    attempt: int = 1,
    started_at: datetime = None,
    parent_run_id=None,
) -> ReportRun:
    """Helper: buat ReportRun baru dengan nilai default yang valid."""
    if started_at is None:
        started_at = datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc)
    return ReportRun.create(
        run_id=uuid4(),
        job_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        paper_revision_id="arxiv:2401.12345v1",
        attempt=attempt,
        started_at=started_at,
        parent_run_id=parent_run_id,
    )


def _make_budget(
    hard_call_cap: int = HARD_CALL_CAP,
    llm_calls_actual: int = 0,
    repair_remaining: int = MAX_REPAIR_CYCLES,
    deadline_offset_minutes: int = ATTEMPT_TIMEOUT_MINUTES,
) -> ReportBudget:
    """Helper: buat ReportBudget dengan nilai kustom."""
    now = datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc)
    return ReportBudget(
        hard_call_cap=hard_call_cap,
        llm_calls_actual=llm_calls_actual,
        repair_remaining=repair_remaining,
        deadline_at=now + timedelta(minutes=deadline_offset_minutes),
    )


# ---------------------------------------------------------------------------
# TC-001: consume_llm_call() bisa mencapai tepat 30 call
# ---------------------------------------------------------------------------

class TestBudgetConsumption:
    """TC-001: Konsumsi LLM call sampai batas hard cap (FR-GEN-004)."""

    def test_consume_llm_call_increments_actual_count(self):
        """Setiap consume_llm_call() menaikkan llm_calls_actual sebesar 1."""
        run = _make_run()
        assert run.budget.llm_calls_actual == 0

        run = run.consume_llm_call()
        assert run.budget.llm_calls_actual == 1

        run = run.consume_llm_call()
        assert run.budget.llm_calls_actual == 2

    def test_consume_exactly_30_calls_succeeds(self):
        """TC-001: Run aktif dapat mengonsumsi tepat 30 LLM call tanpa error (FR-GEN-004)."""
        run = _make_run()

        # Konsumsi 30 call satu per satu
        for i in range(HARD_CALL_CAP):
            run = run.consume_llm_call()

        # Setelah 30 call, llm_calls_actual harus tepat 30
        assert run.budget.llm_calls_actual == HARD_CALL_CAP
        assert run.budget.is_exhausted is True

    def test_calls_remaining_decreases_correctly(self):
        """calls_remaining berkurang setiap kali call dikonsumsi."""
        run = _make_run()
        assert run.budget.calls_remaining == HARD_CALL_CAP

        run = run.consume_llm_call()
        assert run.budget.calls_remaining == HARD_CALL_CAP - 1

    def test_run_status_unchanged_after_call_consumption(self):
        """Mengonsumsi call tidak mengubah lifecycle status run."""
        run = _make_run()
        original_status = run.status

        run = run.consume_llm_call()
        assert run.status == original_status

    def test_run_is_immutable_on_call_consumption(self):
        """consume_llm_call() mengembalikan instance baru, bukan mutasi in-place."""
        run = _make_run()
        original_budget = run.budget

        new_run = run.consume_llm_call()

        # Instance lama tidak berubah
        assert run.budget.llm_calls_actual == 0
        # Instance baru berbeda
        assert new_run.budget.llm_calls_actual == 1
        assert new_run is not run


# ---------------------------------------------------------------------------
# TC-002: call ke-31 menghasilkan BudgetExhaustedError
# ---------------------------------------------------------------------------

class TestBudgetExhausted:
    """TC-002: Call melebihi hard cap harus diblokir (FR-GEN-004)."""

    def test_call_beyond_hard_cap_raises_budget_exhausted_error(self):
        """TC-002: Call ke-31 harus melempar BudgetExhaustedError."""
        # Buat budget yang sudah tepat di batas
        budget_at_cap = _make_budget(llm_calls_actual=HARD_CALL_CAP)
        assert budget_at_cap.is_exhausted is True

        # Mencoba consume satu call lagi harus error
        with pytest.raises(BudgetExhaustedError):
            budget_at_cap.with_call_consumed()

    def test_exhausted_budget_via_run_entity(self):
        """BudgetExhaustedError muncul melalui ReportRun.consume_llm_call() setelah 30 call."""
        run = _make_run()

        # Habiskan semua 30 call
        for _ in range(HARD_CALL_CAP):
            run = run.consume_llm_call()

        # Call ke-31 harus diblokir
        with pytest.raises(BudgetExhaustedError):
            run.consume_llm_call()

    def test_budget_exhausted_flag_is_true_at_cap(self):
        """is_exhausted harus True tepat saat llm_calls_actual == hard_call_cap."""
        budget_not_yet = _make_budget(llm_calls_actual=HARD_CALL_CAP - 1)
        budget_at_cap = _make_budget(llm_calls_actual=HARD_CALL_CAP)

        assert budget_not_yet.is_exhausted is False
        assert budget_at_cap.is_exhausted is True


# ---------------------------------------------------------------------------
# TC-003: Terminal run bersifat immutable
# ---------------------------------------------------------------------------

class TestTerminalImmutability:
    """TC-003: Transisi dari status terminal harus diblokir (AID-002, AC-003)."""

    @pytest.mark.parametrize("terminal_status", [
        ReportRunStatus.SUCCEEDED,
        ReportRunStatus.FAILED_TERMINAL,
        ReportRunStatus.CANCELLED,
    ])
    def test_succeeded_run_cannot_transition(self, terminal_status):
        """TC-003: Run dalam status terminal tidak bisa bertransisi ke status lain."""
        run = _make_run()
        now = datetime(2026, 8, 6, 10, 30, 0, tzinfo=timezone.utc)

        # Paksa status terminal langsung via _with_status (untuk test isolation)
        terminal_run = run._with_status(terminal_status, now)
        assert terminal_run.is_terminal() is True

        # Semua transisi harus diblokir
        with pytest.raises(InvalidStatusTransitionError):
            terminal_run.mark_succeeded(now)

        with pytest.raises(InvalidStatusTransitionError):
            terminal_run.mark_failed_retryable("reason", now)

        with pytest.raises(InvalidStatusTransitionError):
            terminal_run.mark_failed_terminal("reason", now)

        with pytest.raises(InvalidStatusTransitionError):
            terminal_run.mark_failed_quota(now)

        with pytest.raises(InvalidStatusTransitionError):
            terminal_run.mark_cancelled(now)

    def test_terminal_run_cannot_consume_llm_call(self):
        """Terminal run tidak bisa mengonsumsi LLM call baru."""
        run = _make_run()
        now = datetime(2026, 8, 6, 10, 30, 0, tzinfo=timezone.utc)
        terminal_run = run._with_status(ReportRunStatus.SUCCEEDED, now)

        with pytest.raises(InvalidStatusTransitionError):
            terminal_run.consume_llm_call()

    def test_non_terminal_statuses_are_not_terminal(self):
        """Non-terminal statuses harus bisa bertransisi."""
        non_terminal = [
            ReportRunStatus.ACTIVE,
            ReportRunStatus.RECONCILING,
            ReportRunStatus.CANCEL_REQUESTED,
            ReportRunStatus.SUCCEEDED_PARTIAL,
            ReportRunStatus.FAILED_RETRYABLE,
            ReportRunStatus.FAILED_QUOTA,
        ]
        for status in non_terminal:
            run = _make_run()
            run_with_status = run._with_status(status, None)
            assert run_with_status.is_terminal() is False, (
                f"Status {status!r} seharusnya non-terminal"
            )


# ---------------------------------------------------------------------------
# TC-004: mark_failed_retryable() pada attempt pertama
# ---------------------------------------------------------------------------

class TestFailedRetryable:
    """TC-004: Kegagalan sementara menghasilkan FAILED_RETRYABLE (FR-GEN-010)."""

    def test_mark_failed_retryable_sets_status(self):
        """TC-004: mark_failed_retryable() pada attempt=1 menghasilkan FAILED_RETRYABLE."""
        run = _make_run(attempt=1)
        now = datetime(2026, 8, 6, 10, 15, 0, tzinfo=timezone.utc)

        retryable_run = run.mark_failed_retryable("provider_timeout", now)

        assert retryable_run.status == ReportRunStatus.FAILED_RETRYABLE
        # attempt TIDAK berubah di domain — job layer yang update attempt_count
        assert retryable_run.attempt == 1
        # budget tidak berubah oleh transisi status
        assert retryable_run.budget == run.budget

    def test_mark_failed_retryable_updates_timestamp(self):
        """mark_failed_retryable() memperbarui updated_at."""
        started_at = datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc)
        run = _make_run(started_at=started_at)
        later = datetime(2026, 8, 6, 10, 5, 0, tzinfo=timezone.utc)

        retryable_run = run.mark_failed_retryable("schema_mismatch", later)

        assert retryable_run.updated_at == later
        assert retryable_run.created_at == started_at  # created_at tidak berubah

    def test_failed_retryable_is_not_terminal(self):
        """FAILED_RETRYABLE bukan status terminal — bisa di-retry."""
        run = _make_run()
        retryable_run = run.mark_failed_retryable("transient_error")

        assert retryable_run.is_terminal() is False

    def test_failed_retryable_can_still_be_marked_terminal(self):
        """Run FAILED_RETRYABLE yang retry ke-3 bisa diubah ke FAILED_TERMINAL."""
        run = _make_run(attempt=3)
        retryable_run = run.mark_failed_retryable("third_attempt_fail")
        terminal_run = retryable_run.mark_failed_terminal("max_attempts_reached")

        assert terminal_run.is_terminal() is True
        assert terminal_run.status == ReportRunStatus.FAILED_TERMINAL


# ---------------------------------------------------------------------------
# Test tambahan: factory dan value object
# ---------------------------------------------------------------------------

class TestReportRunFactory:
    """Verifikasi bahwa ReportRun.create() menghasilkan run yang valid."""

    def test_create_starts_in_active_status(self):
        """Run baru selalu dimulai dalam status ACTIVE."""
        run = _make_run()
        assert run.status == ReportRunStatus.ACTIVE

    def test_create_budget_has_full_cap(self):
        """Budget awal harus memiliki hard_call_cap=30 dan llm_calls_actual=0."""
        run = _make_run()
        assert run.budget.hard_call_cap == HARD_CALL_CAP
        assert run.budget.llm_calls_actual == 0
        assert run.budget.repair_remaining == MAX_REPAIR_CYCLES
        assert not run.budget.is_exhausted

    def test_create_deadline_is_30_minutes_from_started_at(self):
        """Deadline harus tepat 30 menit setelah started_at (FR-GEN-018)."""
        started_at = datetime(2026, 8, 6, 10, 0, 0, tzinfo=timezone.utc)
        run = _make_run(started_at=started_at)

        expected_deadline = started_at + timedelta(minutes=ATTEMPT_TIMEOUT_MINUTES)
        assert run.budget.deadline_at == expected_deadline

    def test_create_with_parent_run_id_for_redrive(self):
        """Re-drive membuat run baru dengan parent_run_id dari run lama (AID-002)."""
        original_run_id = uuid4()
        redrive_run = _make_run(attempt=2, parent_run_id=original_run_id)

        assert redrive_run.parent_run_id == original_run_id
        assert redrive_run.attempt == 2

    def test_create_without_parent_run_id_is_first_attempt(self):
        """Run pertama tidak memiliki parent_run_id."""
        run = _make_run()
        assert run.parent_run_id is None


class TestReportBudget:
    """Unit test khusus untuk ReportBudget value object."""

    def test_budget_is_frozen(self):
        """ReportBudget bersifat immutable — tidak bisa di-mutasi langsung."""
        budget = _make_budget()
        with pytest.raises((AttributeError, TypeError)):
            # frozen dataclass tidak mengizinkan assignment
            budget.llm_calls_actual = 5  # type: ignore

    def test_with_call_consumed_returns_new_instance(self):
        """with_call_consumed() mengembalikan instance baru, bukan mutasi."""
        budget = _make_budget()
        new_budget = budget.with_call_consumed()

        assert budget.llm_calls_actual == 0  # original tidak berubah
        assert new_budget.llm_calls_actual == 1
        assert new_budget is not budget

    def test_repair_remaining_decreases_via_with_repair_consumed(self):
        """with_repair_consumed() mengurangi repair_remaining sebesar 1."""
        budget = _make_budget(repair_remaining=3)
        budget_after = budget.with_repair_consumed()

        assert budget_after.repair_remaining == 2

    def test_repair_remaining_floored_at_zero(self):
        """repair_remaining tidak bisa negatif."""
        budget = _make_budget(repair_remaining=0)
        budget_after = budget.with_repair_consumed()

        assert budget_after.repair_remaining == 0
