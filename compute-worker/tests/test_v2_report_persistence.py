"""Database regression coverage for atomic HTML report v2 publication."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import pytest

from contracts.report_pipeline_v2 import (
    ContentPlanOutput,
    PipelineRunSummary,
    ResearchSignalOutput,
    SectionBodiesOutput,
    StructurePlanOutput,
)
from compute_worker.domain.job import Job, JobOutcome, JobStatus
from compute_worker.domain.v2_report_checkpoint import V2ReportCheckpoint
from compute_worker.service.html_paper_normalizer import (
    NormalizedPaper,
    SourcePosition,
    SourceSection,
)
from compute_worker.service.html_report_pipeline import HtmlReportPipelineResult
from compute_worker.service.report_materializer import HtmlReportMaterializer
from compute_worker.service.report_quality_v2 import V2DeterministicQualityGate
from compute_worker.service.safe_report_renderer import SafeReportHtmlRenderer
from compute_worker.service.v2_report_persistence import (
    AsyncpgV2ArtifactWriterRepository,
    V2ArtifactValidationError,
    V2ArtifactWriter,
    V2ReportPublication,
)
from compute_worker.service.v2_report_execution import V2ReportExecutionService
from compute_worker.domain.router import JobContext


def _paper() -> NormalizedPaper:
    section = SourceSection(
        section_id="S1",
        heading="Abstract",
        source_heading_level=2,
        heading_level=2,
        parent_section_id=None,
        source_order=1,
        direct_text="Source-backed abstract.",
        kind="content_section",
        excluded_reason=None,
        source_position=SourcePosition(line=1, column=0),
    )
    return NormalizedPaper(
        schema_id="normalized-paper",
        schema_version="2.0",
        pipeline_version="html_single_paper_v2",
        paper_identifier="arxiv:2401.12345v1",
        title="Original English Paper Title",
        source_mode="native_arxiv_html",
        source_url="https://arxiv.org/html/2401.12345v1",
        source_hash="sha256:" + "a" * 64,
        source_outline=(section,),
        reportable_outline=(section,),
        visual_manifest=(),
        all_visuals=(),
        formulas=(),
        excluded_section_ids=(),
        source_text="Source-backed abstract.",
    )


async def _setup_job_and_paper(db_pool):
    now = datetime.now(timezone.utc)
    tenant_id, user_id, paper_id, job_id, correlation_id = (uuid4() for _ in range(5))
    worker_id = "worker-v2-persistence"
    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO papers
                (id, tenant_id, user_id, arxiv_id, source_revision, title, abstract_en,
                 status, created_at, updated_at, version)
            VALUES ($1, $2, $3, '2401.12345', 'v1', 'Original English Paper Title',
                    'Source-backed abstract.', 'processing', $4, $4, 1)
            """,
            paper_id, tenant_id, user_id, now,
        )
        await conn.execute(
            """
            INSERT INTO job_queue
                (job_id, tenant_id, user_id, job_type, business_key, contract_version,
                 status, attempt_count, lease_owner, lease_expires_at, heartbeat_at,
                 correlation_id, created_at, updated_at, version)
            VALUES ($1, $2, $3, 'report_generation', $4, '2.0', 'running', 1, $5,
                    $6, $7, $8, $7, $7, 1)
            """,
            job_id, tenant_id, user_id, f"report:html_single_paper_v2:{paper_id}",
            worker_id, now + timedelta(minutes=30), now, correlation_id,
        )
        await conn.execute(
            """
            INSERT INTO job_attempts
                (id, job_id, attempt_number, started_at, status, created_at, updated_at)
            VALUES ($1, $2, 1, $3, 'running', $3, $3)
            """,
            uuid4(), job_id, now,
        )
    return (
        Job(
            job_id=job_id, tenant_id=tenant_id, user_id=user_id,
            job_type="report_generation", business_key=f"report:html_single_paper_v2:{paper_id}",
            status=JobStatus.RUNNING, attempt_count=1, lease_owner=worker_id,
            lease_expires_at=now + timedelta(minutes=30), heartbeat_at=now,
            correlation_id=correlation_id, created_at=now, updated_at=now,
        ),
        paper_id,
        worker_id,
    )


def _publication(job: Job, paper_id, *, quality_passed: bool = True) -> V2ReportPublication:
    paper = _paper()
    content_plan = ContentPlanOutput(
        key_findings=[{
            "finding_id": "finding-1", "source_section_ids": ["S1"],
            "evidence_refs": ["source:S1"], "summary": "Source-backed abstract.",
        }]
    )
    structure_plan = StructurePlanOutput(report_sections=[{
        "source_section_id": "S1", "heading": "Abstract", "heading_level": 2,
        "section_kind": "content_section", "purpose_id": "abstract_summary",
        "key_point_ids": ["finding-1"],
    }])
    bodies = SectionBodiesOutput(section_bodies=[{
        "source_section_id": "S1",
        "prose_indonesian": "Bagian ini merangkum abstrak berdasarkan sumber asli.",
        "evidence_refs": ["source:S1"],
    }])
    report = HtmlReportMaterializer().materialize(
        paper=paper, content_plan=content_plan, structure_plan=structure_plan, section_bodies=bodies,
    )
    quality = V2DeterministicQualityGate().evaluate(
        paper=paper, content_plan=content_plan, structure_plan=structure_plan,
        section_bodies=bodies, report=report,
    ).quality
    if not quality_passed:
        quality = quality.model_copy(update={"passed": False, "deterministic_findings": [
            {
                "finding_id": "test:quality", "code": "TEST_QUALITY_FAILURE", "severity": "error",
                "category": "policy", "message": "forced test failure",
            }
        ]})
    rendered = SafeReportHtmlRenderer().render(
        report=report, paper=paper, controlled_asset_urls={},
    )
    signal = ResearchSignalOutput(
        data={
            "main_topic": "Source-grounded report", "problem_addressed": "Unsafe output",
            "approach": "Deterministic materialization", "results": "Validated report",
            "remaining_gap": None,
        },
        evidence_refs=["source:S1"],
    )
    summary = PipelineRunSummary(
        terminal_outcome="succeeded", executed_stages=[], effective_models={},
        provider_requests_used=0, provider_request_cap=30, attempts=[],
    )
    run_id = uuid4()
    created_at = datetime.now(timezone.utc)
    checkpoint = V2ReportCheckpoint(
        run_id=run_id, job_id=job.id, tenant_id=job.tenant_id, user_id=job.user_id,
        source_hash=paper.source_hash, completed_stages=("rendered",), next_stage="published",
        checkpoint_hash="", created_at=created_at, updated_at=created_at,
    )
    checkpoint = replace(checkpoint, checkpoint_hash=checkpoint.compute_hash())
    return V2ReportPublication(
        tenant_id=job.tenant_id, user_id=job.user_id, paper_id=paper_id, job_id=job.id,
        run_id=run_id, paper=paper,
        result=HtmlReportPipelineResult(
            status="SUCCEEDED", events=(), summary=summary, content_plan=content_plan,
            structure_plan=structure_plan, section_bodies=bodies, quality=quality, report=report,
            signal=signal, rendered_html=rendered,
        ),
        checkpoint=checkpoint,
    )


@pytest.mark.asyncio
async def test_v2_publication_commits_report_and_every_versioned_artifact_atomically(db_pool):
    job, paper_id, worker_id = await _setup_job_and_paper(db_pool)
    publication = _publication(job, paper_id)

    result = await V2ArtifactWriter(
        AsyncpgV2ArtifactWriterRepository(db_pool), worker_id
    ).persist_result(publication, job)

    assert result is JobOutcome.SUCCEEDED
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT r.pipeline_version, r.content_hash, a.pipeline_version AS artifact_version,
                   a.rendered_html_hash, a.content_plan_json, a.checkpoint_json,
                   j.status AS job_status, p.status AS paper_status
            FROM reports r
            JOIN report_pipeline_artifacts a ON a.report_id = r.id
            JOIN job_queue j ON j.job_id = r.job_id
            JOIN papers p ON p.id = r.paper_id
            WHERE r.job_id = $1
            """,
            job.id,
        )
        attempt_status = await conn.fetchval(
            "SELECT status FROM job_attempts WHERE job_id = $1 AND attempt_number = 1",
            job.id,
        )
    assert row["pipeline_version"] == "html_single_paper_v2"
    assert row["artifact_version"] == "html_single_paper_v2"
    assert row["content_hash"] == publication.markdown_hash
    assert row["rendered_html_hash"] == publication.result.rendered_html.content_hash
    content_plan = row["content_plan_json"]
    checkpoint = row["checkpoint_json"]
    if isinstance(content_plan, str):
        content_plan = json.loads(content_plan)
    if isinstance(checkpoint, str):
        checkpoint = json.loads(checkpoint)
    assert content_plan["schema_version"] == "2.0"
    assert checkpoint["pipeline_version"] == "html_single_paper_v2"
    assert row["job_status"] == "succeeded"
    assert row["paper_status"] == "report_ready"
    assert attempt_status == "succeeded"


@pytest.mark.asyncio
async def test_v2_publication_success_is_idempotent_across_lease_completion(db_pool):
    job, paper_id, worker_id = await _setup_job_and_paper(db_pool)
    publication = _publication(job, paper_id)
    writer = V2ArtifactWriter(
        AsyncpgV2ArtifactWriterRepository(db_pool), worker_id
    )

    assert await writer.persist_result(publication, job) is JobOutcome.SUCCEEDED
    assert await writer.persist_result(publication, job) is JobOutcome.SUCCEEDED

    async with db_pool.acquire() as conn:
        event_count = await conn.fetchval(
            "SELECT count(*) FROM job_events WHERE job_id = $1 AND event_type = 'job_succeeded'",
            job.id,
        )
    assert event_count == 1


@pytest.mark.asyncio
async def test_v2_invalid_publication_writes_no_partial_rows(db_pool):
    job, paper_id, worker_id = await _setup_job_and_paper(db_pool)
    publication = _publication(job, paper_id, quality_passed=False)

    with pytest.raises(V2ArtifactValidationError, match="quality gate did not pass"):
        await V2ArtifactWriter(
            AsyncpgV2ArtifactWriterRepository(db_pool), worker_id
        ).persist_result(publication, job)

    async with db_pool.acquire() as conn:
        counts = await conn.fetchrow(
            """
            SELECT (SELECT count(*) FROM reports WHERE job_id = $1) AS reports,
                   (SELECT count(*) FROM report_pipeline_artifacts WHERE job_id = $1) AS artifacts,
                   (SELECT status FROM job_queue WHERE job_id = $1) AS job_status
            """,
            job.id,
        )
    assert counts["reports"] == 0
    assert counts["artifacts"] == 0
    assert counts["job_status"] == "running"


@pytest.mark.asyncio
async def test_v2_execution_service_wires_graph_output_to_the_v2_artifact_writer(db_pool):
    job, paper_id, worker_id = await _setup_job_and_paper(db_pool)
    expected = _publication(job, paper_id)

    class SourceLoader:
        async def load(self, received_job):
            assert received_job.id == job.id
            return expected.paper, {}

    class Graph:
        async def execute(self, *, paper, controlled_asset_urls):
            assert paper == expected.paper
            assert controlled_asset_urls == {}
            return expected.result

    class Writer:
        async def persist_result(self, publication, received_job, *, now):
            assert received_job.id == job.id
            assert publication.paper_id == paper_id
            assert publication.result == expected.result
            assert publication.checkpoint.is_hash_valid()
            return JobOutcome.SUCCEEDED

    outcome = await V2ReportExecutionService(
        source_loader=SourceLoader(), graph=Graph(), artifact_writer=Writer()
    ).handle(
        job,
        JobContext(
            worker_id=worker_id,
            correlation_id=job.correlation_id,
            deadline=datetime.now(timezone.utc) + timedelta(minutes=30),
        ),
    )

    assert outcome is JobOutcome.SUCCEEDED
