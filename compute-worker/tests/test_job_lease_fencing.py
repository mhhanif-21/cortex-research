"""Regresi PostgreSQL untuk callback lease dan completion dari attempt usang."""

from datetime import datetime, timedelta, timezone

import pytest

from compute_worker.domain.job import JobOutcome
from compute_worker.repository.job_repository import WorkerJobRepository
from test_job_repository import setup_job


@pytest.mark.asyncio
@pytest.mark.parametrize("same_owner", [False, True])
async def test_reclaimed_attempt_cannot_renew_or_complete(db_pool, same_owner):
    """Nomor attempt melindungi job baru walaupun worker memakai identitas sama."""
    repo = WorkerJobRepository(db_pool)
    await setup_job(db_pool)
    now = datetime.now(timezone.utc)
    old = await repo.claim_next("owner-a", now)
    expired = old.lease_expires_at + timedelta(seconds=1)
    assert await repo.reclaim_expired(expired) == 1
    async with db_pool.acquire() as conn:
        await conn.execute("UPDATE job_queue SET next_attempt_at=$1 WHERE job_id=$2", expired, old.id)
    current = await repo.claim_next("owner-a" if same_owner else "owner-b", expired)
    assert current.attempt_count == old.attempt_count + 1
    assert not await repo.renew_lease(old, expired + timedelta(minutes=30), now=expired)
    assert not await repo.complete_atomically(old, JobOutcome.FAILED, "stale", now=expired)
    assert await repo.complete_atomically(current, JobOutcome.SUCCEEDED, now=expired)
    assert not await repo.complete_atomically(old, JobOutcome.FAILED, "stale", now=expired)
    assert not await repo.complete_atomically(current, JobOutcome.SUCCEEDED, now=expired)
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT status FROM job_queue WHERE job_id=$1", old.id) == "succeeded"
        assert await conn.fetchval("SELECT count(*) FROM job_events WHERE job_id=$1", old.id) == 1


@pytest.mark.asyncio
async def test_expired_owner_cannot_extend_or_finish(db_pool):
    """Lease kadaluarsa tidak dapat dihidupkan kembali sebelum reclaim berjalan."""
    repo = WorkerJobRepository(db_pool)
    await setup_job(db_pool)
    job = await repo.claim_next("owner", datetime.now(timezone.utc))
    expired = job.lease_expires_at
    assert not await repo.renew_lease(job, expired + timedelta(minutes=1), now=expired)
    assert not await repo.complete_atomically(job, JobOutcome.FAILED, now=expired)


@pytest.mark.asyncio
async def test_same_owner_stale_publication_cannot_publish(db_pool):
    """Publikasi tetap menolak attempt usang meskipun nama worker tidak berubah."""
    from compute_worker.service.v2_report_persistence import AsyncpgV2ArtifactWriterRepository, V2ArtifactStateError, V2ArtifactWriter
    from test_v2_report_persistence import _setup_job_and_paper, _publication

    job, paper_id, owner = await _setup_job_and_paper(db_pool)
    async with db_pool.acquire() as conn:
        await conn.execute("UPDATE job_queue SET attempt_count=attempt_count+1 WHERE job_id=$1", job.id)
    writer = V2ArtifactWriter(AsyncpgV2ArtifactWriterRepository(db_pool), owner)
    with pytest.raises(V2ArtifactStateError, match="own job lease"):
        await writer.persist_result(_publication(job, paper_id), job)
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM reports WHERE job_id=$1", job.id) == 0


@pytest.mark.asyncio
async def test_publication_rechecks_expiry_before_terminal_update(db_pool, monkeypatch):
    """Lease yang berakhir saat penulisan payload menggulung seluruh artefak publikasi."""
    from compute_worker.service.v2_report_persistence import AsyncpgV2ArtifactWriterRepository, V2ArtifactStateError, V2ArtifactWriter
    from test_v2_report_persistence import _setup_job_and_paper, _publication

    job, paper_id, owner = await _setup_job_and_paper(db_pool)
    repository = AsyncpgV2ArtifactWriterRepository(db_pool)
    original = repository._build_payload

    async def expire_during_write(context, publication):
        """Menyimulasikan lease berakhir setelah penulisan artefak dalam transaksi."""
        payload = await original(context, publication)
        await context.conn.execute("UPDATE job_queue SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE job_id=$1", job.id)
        return payload

    monkeypatch.setattr(repository, "_build_payload", expire_during_write)
    with pytest.raises(V2ArtifactStateError):
        await V2ArtifactWriter(repository, owner).persist_result(_publication(job, paper_id), job)
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM reports WHERE job_id=$1", job.id) == 0


@pytest.mark.asyncio
async def test_terminal_reclaim_marks_paper_failed_in_same_transaction(db_pool):
    """Reclaim pada batas retry tidak meninggalkan paper pada status processing."""
    from test_job_repository import setup_paper
    from uuid import uuid4

    repo = WorkerJobRepository(db_pool)
    tenant, user = uuid4(), uuid4()
    paper_id = await setup_paper(db_pool, "processing", tenant, user)
    now = datetime.now(timezone.utc)
    await setup_job(db_pool, status="running", lease_expires_at=now-timedelta(seconds=1),
                    attempt_count=3, tenant_id=tenant, user_id=user,
                    job_type="report_generation_v2", business_key=f"report:html_single_paper_v2:{paper_id}")
    assert await repo.reclaim_expired(now) == 1
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT status FROM papers WHERE id=$1", paper_id) == "report_failed"
