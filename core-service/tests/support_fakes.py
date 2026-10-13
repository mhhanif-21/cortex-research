"""Fake dan mock adapter khusus pengujian yang dipindahkan dari paket produksi."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import List, Optional

from tests.support_arxiv_adapter import ArxivAdapter, ArxivMetadata
from tests.support_audit import AuditEvent, AuditRepository
from tests.support_category import Category
from tests.support_category_repository import CategoryRepository
from core_service.domain.exclusion_repository import ExclusionRepository
from core_service.domain.job_repository import JobRepository
from tests.support_library import LibraryFilter, ReportLibraryRepository, ReportSummary
from core_service.domain.paper import Paper, PaperStatus
from core_service.domain.paper_repository import PaperRepository
from core_service.domain.quota_service import QuotaService
from tests.support_research_goal import ResearchGoal, ResearchGoalRepository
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


class MockAuditRepository(AuditRepository):
    """Repositori audit in-memory untuk memverifikasi redaksi metadata."""

    def __init__(self):
        self.events = []

    def save(self, event: AuditEvent) -> None:
        self.events.append(event)


class MockCategoryRepository(CategoryRepository):
    """Repositori kategori in-memory untuk pengujian domain kategori."""

    def __init__(self):
        self.categories = {}

    def save(self, category: Category) -> None:
        self.categories[(category.tenant_id, category.user_id, category.id)] = category

    def get(self, tenant_id: str, user_id: str, category_id: str) -> Optional[Category]:
        return self.categories.get((tenant_id, user_id, category_id))

    def get_by_name(self, tenant_id: str, user_id: str, name: str) -> Optional[Category]:
        for cat in self.categories.values():
            if cat.tenant_id == tenant_id and cat.user_id == user_id and cat.name.lower() == name.lower() and not cat.is_archived():
                return cat
        return None

    def get_all_active(self, tenant_id: str, user_id: str) -> List[Category]:
        active = []
        for cat in self.categories.values():
            if cat.tenant_id == tenant_id and cat.user_id == user_id and not cat.is_archived():
                active.append(cat)
        return active

    def get_active_unlocked(self, tenant_id: str, user_id: str) -> List[Category]:
        unlocked = []
        for cat in self.categories.values():
            if cat.tenant_id == tenant_id and cat.user_id == user_id and not cat.is_archived() and not cat.is_locked:
                unlocked.append(cat)
        return unlocked


class MockResearchGoalRepository(ResearchGoalRepository):
    """Repositori research goal in-memory untuk pengujian versi goal."""

    def __init__(self):
        self.goals = {}

    def save(self, goal: ResearchGoal) -> None:
        self.goals[goal.id] = goal

    def get_active(self, tenant_id: str, user_id: str) -> Optional[ResearchGoal]:
        for goal in self.goals.values():
            if goal.tenant_id == tenant_id and goal.user_id == user_id and goal.is_active():
                return goal
        return None


class MockReportLibraryRepository(ReportLibraryRepository):
    """Repositori pustaka laporan in-memory untuk pengujian filter dan rating."""

    def __init__(self):
        self.reports = {}

    def save(self, report: ReportSummary) -> None:
        self.reports[report.id] = report

    def search(self, tenant_id: str, user_id: str, filters: LibraryFilter) -> List[ReportSummary]:
        results = []
        for report in self.reports.values():
            if report.tenant_id != tenant_id or report.user_id != user_id:
                continue
            if report.deleted_at is not None:
                continue

            if filters.category and filters.category not in report.categories:
                continue
            if filters.tag and filters.tag not in report.tags:
                continue
            if filters.contribution_type and filters.contribution_type not in report.contribution_types:
                continue
            if filters.date_from and report.generated_at < filters.date_from:
                continue
            if filters.date_to and report.generated_at > filters.date_to:
                continue
            if filters.min_rating is not None and (report.rating is None or report.rating < filters.min_rating):
                continue

            if filters.keyword:
                kw = filters.keyword.lower()
                if kw not in report.title.lower() and kw not in report.content_markdown.lower():
                    continue

            results.append(report)

        return results

    def rate_report(self, tenant_id: str, user_id: str, report_id: str, score: int) -> None:
        if report_id in self.reports:
            report = self.reports[report_id]
            if report.tenant_id == tenant_id and report.user_id == user_id and report.deleted_at is None:
                report.rating = score

    def delete_report(self, tenant_id: str, user_id: str, report_id: str) -> bool:
        if report_id in self.reports:
            report = self.reports[report_id]
            if report.tenant_id == tenant_id and report.user_id == user_id:
                if report.deleted_at is None:
                    report.deleted_at = datetime.now()
                return True
        return False
