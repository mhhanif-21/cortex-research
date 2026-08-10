"""S5-T07 PostgreSQL integration tests for atomic report persistence."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from contracts.report_schemas import (
    CanonicalReportEnvelope,
    CanonicalSignalEnvelope,
    CompressedSignalData,
    EvidenceReference,
    LineageMetadata,
    ProducerMetadata,
    ReportDraftOutput,
    ReportQualityOutput,
    SignalQuality,
)
from compute_worker.domain.job import Job, JobOutcome, JobStatus
from compute_worker.service.artifact_writer import (
    ArtifactStateError,
    ArtifactValidationError,
    ArtifactWriter,
    AsyncpgArtifactWriterRepository,
    ReportContributionTag,
    ValidatedReport,
)


def _hash(value: str = "a") -> str:
    return f"sha256:{value * 64}"


def _evidence() -> EvidenceReference:
    quote = "The method uses a bounded replay fixture."
    return EvidenceReference(
        evidence_id="evidence-001",
        source_id="arxiv:2401.12345v2",
        quote=quote,
        relation="supports",
        quote_hash=f"sha256:{sha256(quote.encode('utf-8')).hexdigest()}",
    )


async def _setup_job_and_paper(
    db_pool,
    *,
    paper_status: str = "processing",
    lease_owner: str = "worker-s5-t07",
):
    now = datetime.now(timezone.utc)
    tenant_id = uuid4()
    user_id = uuid4()
    paper_id = uuid4()
    job_id = uuid4()
    correlation_id = uuid4()

    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO papers
                (id, tenant_id, user_id, arxiv_id, source_revision, title,
                 abstract_en, status, created_at, updated_at, version)
            VALUES ($1, $2, $3, '2401.12345', 'v2', 'Test Paper',
                    'English abstract', $4, $5, $5, 1)
            """,
            paper_id,
            tenant_id,
            user_id,
            paper_status,
            now,
        )
        await conn.execute(
            """
            INSERT INTO job_queue
                (job_id, tenant_id, user_id, job_type, business_key,
                 status, attempt_count, lease_owner, lease_expires_at,
                 heartbeat_at, correlation_id, created_at, updated_at, version)
            VALUES ($1, $2, $3, 'report_generation', $4, 'running', 1,
                    $5, $6, $7, $8, $7, $7, 1)
            """,
            job_id,
            tenant_id,
            user_id,
            str(paper_id),
            lease_owner,
            now + timedelta(minutes=30),
            now,
            correlation_id,
        )

    job = Job(
        job_id=job_id,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="report_generation",
        business_key=str(paper_id),
        status=JobStatus.RUNNING,
        attempt_count=1,
        lease_owner=lease_owner,
        lease_expires_at=now + timedelta(minutes=30),
        heartbeat_at=now,
        correlation_id=correlation_id,
        created_at=now,
        updated_at=now,
    )
    return job, paper_id


def _outcome(job: Job, paper_id: UUID, *, tags=(), asset_refs=()) -> ValidatedReport:
    run_id = uuid4()
    evidence = _evidence()
    report = CanonicalReportEnvelope(
        schema_id="report-draft-output",
        status="complete",
        data=ReportDraftOutput(
            markdown_content="# Ringkasan\n\nLaporan tervalidasi.",
            source_evidence_refs=[evidence.evidence_id],
        ),
        evidence_refs=[evidence],
        producer=ProducerMetadata(
            node_id="3_write",
            prompt_version="report-v1",
            model_provider="fake",
            model_version="fake-model",
        ),
        lineage=LineageMetadata(
            run_id=run_id,
            job_id=job.id,
            input_hash=_hash("b"),
            output_hash=_hash("c"),
        ),
        quality=ReportQualityOutput(
            passed=True,
            evidence_coverage_status="complete",
        ),
    )
    signal = CanonicalSignalEnvelope(
        status="complete",
        data=CompressedSignalData(
            main_topic="Replayable report generation",
            problem_addressed="Partial writes must not publish reports",
            approach="Use one PostgreSQL transaction",
            results="All rows commit together",
            remaining_gap=None,
        ),
        evidence_refs=[evidence],
        producer=ProducerMetadata(
            node_id="5_signal",
            prompt_version="signal-v1",
            model_provider="fake",
            model_version="fake-model",
        ),
        lineage=LineageMetadata(
            run_id=run_id,
            job_id=job.id,
            input_hash=_hash("b"),
            output_hash=_hash("d"),
        ),
        quality=SignalQuality(
            validation_status="passed",
            grounding_status="passed",
        ),
    )
    return ValidatedReport(
        tenant_id=job.tenant_id,
        user_id=job.user_id,
        paper_id=paper_id,
        job_id=job.id,
        report=report,
        signal=signal,
        tags=tuple(tags),
        asset_refs=tuple(asset_refs),
    )


async def _counts(db_pool, job: Job, paper_id: UUID):
    async with db_pool.acquire() as conn:
        return await conn.fetchrow(
            """
            SELECT
                (SELECT count(*) FROM reports WHERE job_id = $1) AS reports,
                (SELECT count(*) FROM report_signals rs JOIN reports r ON r.id = rs.report_id WHERE r.job_id = $1) AS signals,
                (SELECT count(*) FROM report_contribution_tags rct JOIN reports r ON r.id = rct.report_id WHERE r.job_id = $1) AS tags,
                (SELECT count(*) FROM exclusions WHERE paper_id = $2) AS exclusions,
                (SELECT count(*) FROM job_events WHERE job_id = $1 AND event_type = 'job_succeeded') AS success_events,
                (SELECT status FROM papers WHERE id = $2) AS paper_status,
                (SELECT status FROM job_queue WHERE job_id = $1) AS job_status
            """,
            job.id,
            paper_id,
        )


@pytest.mark.asyncio
async def test_valid_report_persists_all_rows_atomically(db_pool):
    job, paper_id = await _setup_job_and_paper(db_pool)
    outcome = _outcome(
        job,
        paper_id,
        tags=[ReportContributionTag("dimension_2", "METODE_BARU")],
        asset_refs=["figure-1"],
    )
    writer = ArtifactWriter(AsyncpgArtifactWriterRepository(db_pool), "worker-s5-t07")

    result = await writer.persist_report(outcome, job)

    assert result is JobOutcome.SUCCEEDED
    counts = await _counts(db_pool, job, paper_id)
    assert counts["reports"] == 1
    assert counts["signals"] == 1
    assert counts["tags"] == 1
    assert counts["exclusions"] == 1
    assert counts["success_events"] == 1
    assert counts["paper_status"] == "report_ready"
    assert counts["job_status"] == "succeeded"

    async with db_pool.acquire() as conn:
        event = await conn.fetchrow(
            "SELECT payload FROM job_events WHERE job_id = $1 AND event_type = 'job_succeeded'",
            job.id,
        )
    payload = event["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload["asset_refs"] == ["figure-1"]


@pytest.mark.asyncio
async def test_invalid_signal_is_rejected_before_any_write(db_pool):
    job, paper_id = await _setup_job_and_paper(db_pool)
    valid = _outcome(job, paper_id)
    invalid_signal = valid.signal.model_copy(
        update={"quality": SignalQuality(validation_status="failed", grounding_status="failed")}
    )
    writer = ArtifactWriter(AsyncpgArtifactWriterRepository(db_pool), "worker-s5-t07")

    with pytest.raises(ArtifactValidationError, match="signal quality validation failed"):
        invalid = replace(valid, signal=invalid_signal)
        await writer.persist_report(invalid, job)

    counts = await _counts(db_pool, job, paper_id)
    assert counts["reports"] == 0
    assert counts["signals"] == 0
    assert counts["job_status"] == "running"
    assert counts["paper_status"] == "processing"


@pytest.mark.asyncio
async def test_paper_state_mismatch_rolls_back_without_partial_rows(db_pool):
    job, paper_id = await _setup_job_and_paper(db_pool, paper_status="accepted")
    writer = ArtifactWriter(AsyncpgArtifactWriterRepository(db_pool), "worker-s5-t07")

    with pytest.raises(ArtifactStateError, match="paper is not processing"):
        await writer.persist_report(_outcome(job, paper_id), job)

    counts = await _counts(db_pool, job, paper_id)
    assert counts["reports"] == 0
    assert counts["signals"] == 0
    assert counts["exclusions"] == 0
    assert counts["job_status"] == "running"
    assert counts["paper_status"] == "accepted"


@pytest.mark.asyncio
async def test_duplicate_completion_returns_existing_outcome_without_duplicates(db_pool):
    job, paper_id = await _setup_job_and_paper(db_pool)
    outcome = _outcome(job, paper_id)
    writer = ArtifactWriter(AsyncpgArtifactWriterRepository(db_pool), "worker-s5-t07")

    first = await writer.persist_report(outcome, job)
    second = await writer.persist_report(outcome, job)

    assert first is JobOutcome.SUCCEEDED
    assert second is JobOutcome.SUCCEEDED
    counts = await _counts(db_pool, job, paper_id)
    assert counts["reports"] == 1
    assert counts["signals"] == 1
    assert counts["exclusions"] == 1
    assert counts["success_events"] == 1


@pytest.mark.asyncio
async def test_tag_insert_failure_rolls_back_prior_report_and_signal(db_pool):
    job, paper_id = await _setup_job_and_paper(db_pool)
    duplicate_tag = ReportContributionTag("dimension_2", "METODE_BARU")
    outcome = _outcome(job, paper_id, tags=[duplicate_tag, duplicate_tag])
    writer = ArtifactWriter(AsyncpgArtifactWriterRepository(db_pool), "worker-s5-t07")

    with pytest.raises(Exception):
        await writer.persist_report(outcome, job)

    counts = await _counts(db_pool, job, paper_id)
    assert counts["reports"] == 0
    assert counts["signals"] == 0
    assert counts["tags"] == 0
    assert counts["job_status"] == "running"
    assert counts["paper_status"] == "processing"
