"""Pengujian database publikasi atomik laporan format non-v2."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import pytest

from compute_worker.domain.job import Job, JobOutcome, JobStatus
from compute_worker.service.report_formats.artifacts import FormatArtifacts
from compute_worker.service.report_formats.persistence import (
    AsyncpgFormatArtifactWriter,
    FormatPublication,
)


async def _setup_job_and_paper(db_pool):
    now = datetime.now(timezone.utc)
    tenant_id, user_id, paper_id, job_id, correlation_id = (uuid4() for _ in range(5))
    worker_id = "worker-format-persistence"
    pipeline_version = "prose_summary_v1"
    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO papers
                (id, tenant_id, user_id, arxiv_id, source_revision, title, abstract_en,
                 status, created_at, updated_at, version)
            VALUES ($1, $2, $3, '2608.20627', 'v1', 'Original English Paper Title',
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
            VALUES ($1, $2, $3, 'report_generation_v2', $4, '2.0', 'running', 1, $5,
                    $6, $7, $8, $7, $7, 1)
            """,
            job_id, tenant_id, user_id, f"report:{pipeline_version}:{paper_id}",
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
    job = Job(
        job_id=job_id, tenant_id=tenant_id, user_id=user_id,
        job_type="report_generation_v2", business_key=f"report:{pipeline_version}:{paper_id}",
        status=JobStatus.RUNNING, attempt_count=1, lease_owner=worker_id,
        lease_expires_at=now + timedelta(minutes=30), heartbeat_at=now,
        correlation_id=correlation_id, created_at=now, updated_at=now,
    )
    return job, paper_id, worker_id


def _publication(job: Job, paper_id) -> FormatPublication:
    artifacts = FormatArtifacts(
        pipeline_version="prose_summary_v1",
        graph_version="prose-summary-graph-v1",
        final_markdown="**Masalah.** Ringkasan prosa dari paper sumber.\n",
        gate={"version": "report-format-prose-summary@1.0", "passed": True, "findings": []},
        stage_payloads={"outline": {"paragraphs": []}},
        models={"format_outline": "fake-model"},
        logical_calls=3,
        verification_issues=(),
    )
    return FormatPublication(
        tenant_id=job.tenant_id,
        user_id=job.user_id,
        paper_id=paper_id,
        pipeline_version="prose_summary_v1",
        graph_version="prose-summary-graph-v1",
        source_hash="sha256:" + "b" * 64,
        artifacts=artifacts,
    )


@pytest.mark.asyncio
async def test_format_publication_writes_report_and_format_payload_atomically(db_pool):
    job, paper_id, worker_id = await _setup_job_and_paper(db_pool)
    publication = _publication(job, paper_id)

    outcome = await AsyncpgFormatArtifactWriter(db_pool).persist_success(
        publication, job, worker_id, datetime.now(timezone.utc)
    )

    assert outcome is JobOutcome.SUCCEEDED
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT r.pipeline_version, a.pipeline_version AS artifact_version, a.format_payload,
                   a.section_bodies_json, j.status AS job_status, p.status AS paper_status
            FROM reports r
            JOIN report_pipeline_artifacts a ON a.report_id = r.id
            JOIN job_queue j ON j.job_id = r.job_id
            JOIN papers p ON p.id = r.paper_id
            WHERE r.job_id = $1
            """,
            job.id,
        )
    assert row["pipeline_version"] == "prose_summary_v1"
    assert row["artifact_version"] == "prose_summary_v1"
    assert row["section_bodies_json"] is None
    payload = row["format_payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload["logical_calls"] == 3
    assert payload["models"]["format_outline"] == "fake-model"
    assert row["job_status"] == "succeeded"
    assert row["paper_status"] == "report_ready"


@pytest.mark.asyncio
async def test_format_publication_success_is_idempotent(db_pool):
    job, paper_id, worker_id = await _setup_job_and_paper(db_pool)
    publication = _publication(job, paper_id)
    writer = AsyncpgFormatArtifactWriter(db_pool)

    assert await writer.persist_success(publication, job, worker_id, datetime.now(timezone.utc)) is JobOutcome.SUCCEEDED
    assert await writer.persist_success(publication, job, worker_id, datetime.now(timezone.utc)) is JobOutcome.SUCCEEDED

    async with db_pool.acquire() as conn:
        event_count = await conn.fetchval(
            "SELECT count(*) FROM job_events WHERE job_id = $1 AND event_type = 'job_succeeded'",
            job.id,
        )
    assert event_count == 1
