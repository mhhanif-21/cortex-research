"""Deterministic checks that do not require provider or database access."""

from compute_worker.job_runner import (
    DEFAULT_MAX_WAKE_JOBS,
    MAX_ALLOWED_WAKE_JOBS,
    read_max_wake_jobs,
)


def test_worker_runner_uses_bounded_default(monkeypatch):
    """The Job runner has a finite default batch size."""

    monkeypatch.delenv("MAX_WAKE_JOBS", raising=False)

    assert read_max_wake_jobs() == DEFAULT_MAX_WAKE_JOBS


def test_worker_runner_rejects_unbounded_batch(monkeypatch):
    """A value above the safety ceiling cannot create an unbounded run."""

    monkeypatch.setenv("MAX_WAKE_JOBS", str(MAX_ALLOWED_WAKE_JOBS + 1))

    try:
        read_max_wake_jobs()
    except ValueError as exc:
        assert "between" in str(exc)
    else:
        raise AssertionError("unbounded MAX_WAKE_JOBS value was accepted")
