"""Pengujian hasil job, pelestarian kode kegagalan, dan completion dengan lease sah."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4
import pytest

from compute_worker.domain.job import Job, JobOutcome, JobStatus, JobExecutionResult
from compute_worker.domain.router import JobContext, JobHandler, JobRouter
from compute_worker.service.lease_manager import LeaseManager


def _make_test_job(job_type: str = "report_generation_v2") -> Job:
    """Membentuk job yang sudah diklaim worker dengan lease dan attempt aktif."""
    now = datetime.now(timezone.utc)
    return Job(
        job_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        job_type=job_type,
        business_key="report:html_single_paper_v2:test-paper",
        status=JobStatus.RUNNING,
        lease_owner="test-worker",
        lease_expires_at=now + timedelta(minutes=30),
        attempt_count=1,
        correlation_id=uuid4(),
        created_at=now,
        updated_at=now,
    )


class _MockHandler(JobHandler):
    def __init__(self, result: JobExecutionResult | JobOutcome):
        self._result = result

    async def handle(self, job: Job, context: JobContext) -> JobExecutionResult | JobOutcome:
        return self._result


def test_job_execution_result_constructors():
    # 1. Success
    succ = JobExecutionResult.success(metrics={"tokens": 1200})
    assert succ.outcome == JobOutcome.SUCCEEDED
    assert succ.retryable is False
    assert succ.failure_code is None
    assert succ.metrics == {"tokens": 1200}

    # 2. Retryable failure with failure_code
    retry = JobExecutionResult.retryable_failure(
        failure_code="FULL_TEXT_HTML_UNAVAILABLE",
        error_reason="HTML source missing",
    )
    assert retry.outcome == JobOutcome.RETRYABLE
    assert retry.retryable is True
    assert retry.failure_code == "FULL_TEXT_HTML_UNAVAILABLE"
    assert retry.error_reason == "HTML source missing"

    # 3. Terminal failure
    term = JobExecutionResult.terminal_failure(
        failure_code="REPORT_QUALITY_FAILED",
        error_reason="Quality gate rejected report",
    )
    assert term.outcome == JobOutcome.FAILED
    assert term.retryable is False
    assert term.failure_code == "REPORT_QUALITY_FAILED"
    assert term.error_reason == "Quality gate rejected report"


@pytest.mark.asyncio
async def test_lease_manager_unpacks_retryable_failure_code():
    """Kode retry diteruskan tanpa diganti alasan umum pada completion yang sah."""
    job = _make_test_job()
    repo = MagicMock()
    repo.reclaim_expired = AsyncMock(return_value=0)
    repo.claim_next = AsyncMock(side_effect=[job, None])
    repo.complete_atomically = AsyncMock(return_value=True)

    router = JobRouter()
    handler = _MockHandler(
        JobExecutionResult.retryable_failure(
            failure_code="PROVIDER_TIMEOUT",
            error_reason="Provider timeout on stage 3",
        )
    )
    router.register(job.type, handler)

    manager = LeaseManager(repository=repo, router=router, worker_id="test-worker")
    count = await manager.execute_bounded_loop(max_jobs=1)

    assert count == 1
    # Verify complete_atomically received retryable outcome AND specific failure code
    repo.complete_atomically.assert_called_once_with(
        job,
        JobOutcome.RETRYABLE,
        "PROVIDER_TIMEOUT",
    )


@pytest.mark.asyncio
async def test_lease_manager_unpacks_terminal_failure_code():
    """Kegagalan terminal disimpan sebelum notifikasi dipanggil dengan kode aslinya."""
    job = _make_test_job()
    repo = MagicMock()
    repo.reclaim_expired = AsyncMock(return_value=0)
    repo.claim_next = AsyncMock(side_effect=[job, None])
    repo.complete_atomically = AsyncMock(return_value=True)

    router = JobRouter()
    handler = _MockHandler(
        JobExecutionResult.terminal_failure(
            failure_code="SOURCE_REJECTED",
            error_reason="Arxiv paper withdrawn or missing",
        )
    )
    router.register(job.type, handler)

    notifier = MagicMock()
    notifier.notify_report_failed = AsyncMock()

    manager = LeaseManager(
        repository=repo,
        router=router,
        worker_id="test-worker",
        report_notifier=notifier,
    )
    count = await manager.execute_bounded_loop(max_jobs=1)

    assert count == 1
    repo.complete_atomically.assert_called_once_with(
        job,
        JobOutcome.FAILED,
        "SOURCE_REJECTED",
    )
    notifier.notify_report_failed.assert_called_once_with(job)


@pytest.mark.asyncio
async def test_v2_report_handler_fails_closed_on_model_route_invalid():
    from compute_worker.service.v2_report_handler import V2ReportJobHandler

    job = _make_test_job()
    handler = V2ReportJobHandler(
        pool_provider=AsyncMock(),
        worker_id="test-worker",
    )
    # Mock _get_service to raise invalid model route RuntimeError
    mock_service = MagicMock()
    mock_service.handle = AsyncMock(side_effect=RuntimeError("model route configuration is missing or incomplete"))
    handler._get_service = AsyncMock(return_value=mock_service)

    context = MagicMock()
    result = await handler.handle(job, context)

    assert isinstance(result, JobExecutionResult)
    assert result.outcome == JobOutcome.FAILED
    assert result.failure_code == "MODEL_ROUTE_INVALID"
    assert result.retryable is False



@pytest.mark.asyncio
async def test_job_repository_complete_atomically_transitions_paper_to_report_failed():
    """Completion attempt aktif menandai paper gagal ketika batas retry harian tercapai."""
    from compute_worker.repository.job_repository import WorkerJobRepository

    paper_id = uuid4()
    job = _make_test_job()
    job = Job(**{**job.__dict__, "business_key": f"report:html_single_paper_v2:{paper_id}"})

    conn = AsyncMock()
    tx = MagicMock()
    tx.__aenter__ = AsyncMock(return_value=None)
    tx.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=tx)

    conn.fetchrow = AsyncMock(return_value={
        "status": "running",
        "lease_owner": job.lease_owner,
        "lease_expires_at": job.lease_expires_at,
        "attempt_count": job.attempt_count,
    })
    conn.fetchval = AsyncMock(return_value=3)  # 3 attempts reached today -> force FAILED
    conn.execute = AsyncMock()

    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    pool.acquire.return_value.__aexit__.return_value = False

    repo = WorkerJobRepository(pool)
    assert await repo.complete_atomically(job, JobOutcome.RETRYABLE, "PROVIDER_BUDGET_EXHAUSTED")

    # Verify that papers table transition to 'report_failed' was executed
    paper_updates = [
        call for call in conn.execute.call_args_list
        if "UPDATE papers" in call[0][0] and "report_failed" in call[0][0]
    ]
    assert len(paper_updates) == 1
    assert paper_updates[0][0][1] == paper_id
    assert paper_updates[0][0][3] == job.tenant_id
    assert paper_updates[0][0][4] == job.user_id


def test_job_repository_reads_retry_environment_variables(monkeypatch):
    """Override retry terbaca dan batas attempt kembali ke 30 menit saat tidak diisi."""
    from compute_worker.repository.job_repository import (
        get_retry_delay_hours,
        get_max_attempts_per_day,
        get_attempt_timeout_minutes,
    )

    # Test custom environment variables
    monkeypatch.setenv("REPORT_RETRY_DELAY_HOURS", "2.5")
    monkeypatch.setenv("REPORT_MAX_ATTEMPTS_PER_DAY", "5")
    monkeypatch.setenv("REPORT_ATTEMPT_TIMEOUT_MINUTES", "45")

    assert get_retry_delay_hours() == 2.5
    assert get_max_attempts_per_day() == 5
    assert get_attempt_timeout_minutes() == 45

    # Test defaults when unset
    monkeypatch.delenv("REPORT_RETRY_DELAY_HOURS", raising=False)
    monkeypatch.delenv("REPORT_MAX_ATTEMPTS_PER_DAY", raising=False)
    monkeypatch.delenv("REPORT_ATTEMPT_TIMEOUT_MINUTES", raising=False)

    assert get_retry_delay_hours() == 4.0
    assert get_max_attempts_per_day() == 3
    assert get_attempt_timeout_minutes() == 30


