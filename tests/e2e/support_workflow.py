"""Pembantu tanggal, job dan header untuk boundary workflow E2E."""

from datetime import date, datetime, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from compute_worker.domain.job import Job, JobStatus


def today() -> date:
    """Mengembalikan tanggal kalender Jakarta yang dipakai fixture workflow terkait."""
    return datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Jakarta")).date()


def build_job(
    tenant_id: UUID, user_id: UUID, job_type: str = "inactivity_autonomous_generation",
    *, status: JobStatus = JobStatus.QUEUED,
) -> Job:
    """Membangun job scoped dengan jenis dan status eksplisit tanpa memasukkannya ke antrean."""
    now = datetime.now(timezone.utc)
    return Job(
        job_id=uuid4(), tenant_id=tenant_id, user_id=user_id, job_type=job_type,
        status=status, created_at=now, updated_at=now,
    )


def triage_headers(harness, user_id: UUID, key: str) -> dict[str, str]:
    """Menyusun header autentikasi, korelasi dan idempotensi untuk mutasi triase."""
    headers = harness.auth_headers(user_id, correlation_id=uuid4())
    headers["Idempotency-Key"] = key
    return headers
