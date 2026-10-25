"""Fake dan mock adapter khusus pengujian yang dipindahkan dari paket produksi."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import List, Optional

from tests.support_arxiv_adapter import ArxivAdapter, ArxivMetadata
from core_service.domain.exclusion_repository import ExclusionRepository
from core_service.domain.job_repository import JobRepository
from core_service.domain.paper import Paper, PaperStatus
from core_service.domain.paper_repository import PaperRepository
from core_service.domain.quota_service import QuotaService
from core_service.domain.sync_resolver import SyncResolver
from contracts.api.v1.jobs import Job
from contracts.api.v1.papers import DailyList, PaperPage
from contracts.api.v1.sync import SyncBatch, SyncBatchResult, SyncResult


class MockArxivAdapter(ArxivAdapter):
    """Adapter metadata arXiv deterministik untuk pengujian tanpa jaringan."""

    def fetch_metadata(self, arxiv_id: str) -> Optional[ArxivMetadata]:
        if arxiv_id == "0000.00000":
            return None

        base_id = arxiv_id
        version = 1

        v_match = re.search(r"(.*)v(\d+)$", arxiv_id)
        if v_match:
            base_id = v_match.group(1)
            version = int(v_match.group(2))
        elif arxiv_id == "2401.12345":
            version = 2
            arxiv_id = f"{arxiv_id}v2"

        is_withdrawn = base_id == "9999.99999"

        return ArxivMetadata(
            arxiv_id=arxiv_id,
            version=version,
            title="Mock Paper Title",
            abstract_en="Mock abstract content",
            authors=["John Doe"],
            is_withdrawn=is_withdrawn,
            latest_version=2 if base_id == "2401.12345" else version,
            published_at="2024-01-01T00:00:00Z",
        )


class MockPaperRepository(PaperRepository):
    """Repositori paper in-memory untuk pengujian unit domain."""

    def __init__(self):
        self.papers = {}
        self.daily_lists = {}

    def list_papers(self, tenant_id: str, cursor: Optional[str], page_size: int) -> PaperPage:
        return PaperPage(items=[], next_cursor=None)

    def get_paper(self, tenant_id: str, paper_id: str) -> Optional[Paper]:
        return self.papers.get((tenant_id, paper_id))

    def save(self, paper: Paper) -> None:
        self.papers[(paper.tenant_id, paper.id)] = paper

    def get_daily_list(self, tenant_id: str, local_date: date) -> Optional[DailyList]:
        return self.daily_lists.get((tenant_id, str(local_date)))

    def get_recent_rejected_papers(self, tenant_id: str, user_id: str, days: int = 7) -> list[Paper]:
        rejected = []
        for (t_id, _p_id), paper in self.papers.items():
            if t_id == tenant_id and paper.user_id == user_id and paper.status == PaperStatus.REJECTED:
                rejected.append(paper)
        return rejected

    def get_pending_papers(self, tenant_id: str, user_id: str) -> list[Paper]:
        deferred = []
        for (t_id, _p_id), paper in self.papers.items():
            if t_id == tenant_id and paper.user_id == user_id and paper.status == PaperStatus.DEFERRED:
                deferred.append(paper)
        return list(reversed(deferred))

    def get_paper_by_arxiv_id(self, tenant_id: str, arxiv_id: str) -> Optional[Paper]:
        for (t_id, _p_id), paper in self.papers.items():
            if t_id == tenant_id and paper.arxiv_id == arxiv_id:
                return paper
        return None


class MockQuotaService(QuotaService):
    """Layanan kuota konfigurabel untuk pengujian jalur defer triase."""

    def __init__(self, has_quota: bool = True):
        self._has_quota = has_quota

    def has_llm_quota(self, tenant_id: str) -> bool:
        return self._has_quota

    def set_quota(self, has_quota: bool) -> None:
        self._has_quota = has_quota


class MockExclusionRepository(ExclusionRepository):
    """Repositori exclusion in-memory untuk pengujian triase."""

    def __init__(self):
        self.exclusions = set()

    def add_exclusion(self, tenant_id: str, user_id: str, paper_id: str, reason: str) -> None:
        self.exclusions.add((tenant_id, user_id, paper_id))

    def remove_exclusion(self, tenant_id: str, user_id: str, paper_id: str) -> None:
        if (tenant_id, user_id, paper_id) in self.exclusions:
            self.exclusions.remove((tenant_id, user_id, paper_id))


class MockSyncResolver(SyncResolver):
    """Resolver sinkronisasi deterministik untuk pengujian kontrak sync."""

    def apply_batch(self, tenant_id: str, user_id: str, batch: SyncBatch) -> SyncBatchResult:
        results: List[SyncResult] = []
        for mut in batch.mutations:
            if mut.client_mutation_id == "00000000-0000-0000-0000-000000000000":
                results.append(SyncResult(client_mutation_id=mut.client_mutation_id, status="duplicate"))
            elif 0 < mut.base_version < 5:
                results.append(
                    SyncResult(
                        client_mutation_id=mut.client_mutation_id,
                        status="conflict",
                        server_version=mut.base_version + 1,
                        conflict={"detail": "Server has newer version"},
                    )
                )
            else:
                results.append(
                    SyncResult(
                        client_mutation_id=mut.client_mutation_id,
                        status="applied",
                        server_version=mut.base_version,
                    )
                )
        return SyncBatchResult(results=results)


class MockJobRepository(JobRepository):
    """Repositori job in-memory deterministik untuk pengujian endpoint job."""

    def __init__(self):
        self._jobs = {
            "valid-job-id": Job(
                job_id="valid-job-id",
                job_type="report_generation",
                status="processing",
                attempt_count=1,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
        }

    def get_job(self, tenant_id: str, job_id: str) -> Optional[Job]:
        if job_id in self._jobs and tenant_id == "t1":
            return self._jobs[job_id]
        return None
