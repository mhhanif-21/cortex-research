"""Pengujian dispatch format laporan dan eksekusi end-to-end dengan fake provider."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from uuid import uuid4

import pytest

from contracts.report_formats import pipeline_version_from_business_key
from compute_worker.domain.job import Job, JobOutcome, JobStatus
from compute_worker.domain.router import JobContext
from compute_worker.service.html_paper_normalizer_models import (
    NormalizedPaper,
    SourcePosition,
    SourceSection,
)
from compute_worker.service.report_formats.execution import FormatReportExecutionService
from compute_worker.service.report_formats.prose import PARAGRAPH_LABELS

INDONESIAN_FILLER = ("adalah", "kata", "yang", "dan", "ini", "untuk")


@dataclass(frozen=True)
class _FakeInvocation:
    payload: Any
    effective_model: str = "fake-model"


class _FakeProvider:
    def __init__(self, responses: list[Mapping[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[str] = []
        self.prepared: list[Any] = []
        self.released: list[Any] = []

    async def prepare_job(self, job: Job) -> None:
        self.prepared.append(job.id)

    def release_job(self, job: Job) -> None:
        self.released.append(job.id)

    async def invoke(self, *, stage: str, request_payload: Mapping[str, Any], validator: Any) -> _FakeInvocation:
        self.calls.append(stage)
        return _FakeInvocation(payload=validator(self._responses.pop(0)))


class _FakeLoader:
    def __init__(self, paper: NormalizedPaper) -> None:
        self._paper = paper
        self.jobs: list[Any] = []

    async def load(self, job: Job) -> tuple[NormalizedPaper, Mapping[str, str]]:
        self.jobs.append(job.id)
        return self._paper, {}


class _FakeWriter:
    def __init__(self) -> None:
        self.publications: list[Any] = []

    async def persist_success(
        self, publication: Any, job: Job, worker_id: str, now: datetime
    ) -> JobOutcome:
        self.publications.append(publication)
        return JobOutcome.SUCCEEDED


def _paper() -> NormalizedPaper:
    section = SourceSection(
        section_id="S1",
        heading="Method",
        source_heading_level=2,
        heading_level=2,
        parent_section_id=None,
        source_order=1,
        direct_text="Hasil 83.00 pada Table 2.",
        kind="content_section",
        excluded_reason=None,
        source_position=SourcePosition(line=1, column=0),
    )
    return NormalizedPaper(
        schema_id="normalized-paper",
        schema_version="2.0",
        pipeline_version="html_single_paper_v2",
        paper_identifier="arxiv:2608.20627v1",
        title="A Study",
        source_mode="native_html",
        source_url="https://arxiv.org/abs/2608.20627v1",
        source_hash="sha256:" + "c" * 64,
        source_outline=(section,),
        reportable_outline=(section,),
        visual_manifest=(),
        all_visuals=(),
        formulas=(),
        excluded_section_ids=(),
        source_text="Hasil 83.00 pada Table 2.",
    )


def _text(words: int = 60) -> str:
    body = [INDONESIAN_FILLER[index % len(INDONESIAN_FILLER)] for index in range(words - 1)]
    return " ".join([*body, "83.00"])


def _job(pipeline_version: str, paper_id) -> Job:
    now = datetime.now(timezone.utc)
    return Job(
        job_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        job_type="report_generation_v2",
        business_key=f"report:{pipeline_version}:{paper_id}",
        status=JobStatus.RUNNING,
        attempt_count=1,
        lease_owner="worker-format",
        lease_expires_at=now + timedelta(minutes=30),
        heartbeat_at=now,
        correlation_id=uuid4(),
        created_at=now,
        updated_at=now,
    )


def _context(worker_id: str) -> JobContext:
    now = datetime.now(timezone.utc)
    return JobContext(
        worker_id=worker_id, correlation_id=uuid4(), deadline=now + timedelta(minutes=30)
    )


def test_business_key_parsing_accepts_supported_and_rejects_unknown():
    paper_id = uuid4()
    assert pipeline_version_from_business_key(f"report:prose_summary_v1:{paper_id}") == "prose_summary_v1"
    with pytest.raises(ValueError):
        pipeline_version_from_business_key(f"report:legacy:{paper_id}")
    with pytest.raises(ValueError):
        pipeline_version_from_business_key("not-a-report-key")


@pytest.mark.asyncio
async def test_format_execution_service_dispatches_and_publishes():
    paper_id = uuid4()
    job = _job("prose_summary_v1", paper_id)
    provider = _FakeProvider(
        [
            {"paragraphs": [{"heading": f"H{index}", "key_points": ["a", "b", "c"]} for index in range(5)]},
            {"paragraphs": [{"label": label, "text": _text()} for label in PARAGRAPH_LABELS]},
            {"issues": ["NONE"], "fixed_output": "x"},
        ]
    )
    loader = _FakeLoader(_paper())
    writer = _FakeWriter()

    outcome = await FormatReportExecutionService(
        source_loader=loader,
        provider=provider,
        artifact_writer=writer,
        worker_id="worker-format",
    ).handle(job, _context("worker-format"))

    assert outcome is JobOutcome.SUCCEEDED
    assert provider.calls == ["format_outline", "format_prose", "format_verify"]
    assert provider.prepared == [job.id]
    assert provider.released == [job.id]
    publication = writer.publications[0]
    assert publication.paper_id == paper_id
    assert publication.pipeline_version == "prose_summary_v1"
    assert publication.artifacts.gate["passed"] is True
