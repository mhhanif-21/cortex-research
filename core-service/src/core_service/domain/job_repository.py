from abc import ABC, abstractmethod
from typing import Optional
from datetime import datetime, timezone
from contracts.api.v1.jobs import Job

class JobRepository(ABC):
    @abstractmethod
    def get_job(self, tenant_id: str, job_id: str) -> Optional[Job]:
        pass

class MockJobRepository(JobRepository):
    def __init__(self):
        self._jobs = {
            "valid-job-id": Job(
                job_id="valid-job-id",
                job_type="report_generation",
                status="processing",
                attempt_count=1,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc)
            )
        }
        
    def get_job(self, tenant_id: str, job_id: str) -> Optional[Job]:
        # Simple mock: if job_id is valid, return it. Tenant scoping simulated here.
        if job_id in self._jobs and tenant_id == "t1":
            return self._jobs[job_id]
        return None

_job_repo = MockJobRepository()

def get_job_repo() -> JobRepository:
    return _job_repo

def set_job_repo(repo: Optional[JobRepository]):
    global _job_repo
    _job_repo = repo if repo is not None else MockJobRepository()
