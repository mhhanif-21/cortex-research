"""Adaptor transaksi PostgreSQL untuk batas publikasi laporan atomik."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.service.artifact_writer_models import (
    ArtifactStateError,
    ValidatedReport,
)
from compute_worker.service.publication_transaction import (
    PublicationContext,
    PublicationMessages,
    PublicationTransactionSpec,
    run_publication_transaction,
)

_ARTIFACT_MESSAGES = PublicationMessages(
    job_missing="job does not exist",
    job_scope="job scope does not match caller job",
    job_not_running="job is not running: {status}",
    job_terminal="terminal job cannot publish report: {status}",
    lease_owner="worker does not own job lease",
    lease_expired="job lease is expired",
    paper_missing="paper does not exist",
    paper_scope="paper scope does not match outcome scope",
    paper_status="paper is not processing: {status}",
    paper_update="paper status update affected {affected} rows",
    job_update="job terminal update affected {affected} rows",
)

_ARTIFACT_SPEC = PublicationTransactionSpec(
    state_error=ArtifactStateError,
    messages=_ARTIFACT_MESSAGES,
    accepted_paper_statuses=("processing",),
    close_attempt=False,
)


class ArtifactWriterRepository(Protocol):
    """Port for the single transaction used by `ArtifactWriter`."""

    async def persist_success(
        self,
        outcome: ValidatedReport,
        job: Job,
        worker_id: str,
        now: datetime,
    ) -> JobOutcome:
        """Persist a new outcome or return an existing idempotent outcome."""


class AsyncpgArtifactWriterRepository:
    """PostgreSQL transaction adapter for the ArtifactWriter port.

    All writes occur after the job row is locked. Any failed statement raises
    inside `conn.transaction`, which makes PostgreSQL roll back every earlier
    insert/update in this completion attempt.
    """

    def __init__(self, pool) -> None:
        self.pool = pool

    async def persist_success(
        self,
        outcome: ValidatedReport,
        job: Job,
        worker_id: str,
        now: datetime,
    ) -> JobOutcome:
        """Menulis seluruh artefak laporan yang tervalidasi dalam satu transaksi database."""
        return await run_publication_transaction(
            self.pool,
            job=job,
            paper_id=outcome.paper_id,
            worker_id=worker_id,
            now=now,
            spec=_ARTIFACT_SPEC,
            duplicate_success=lambda conn, job_id: self._duplicate_success(
                conn, job_id, outcome
            ),
            build_event_payload=lambda context: self._build_payload(context, outcome),
        )

    async def _duplicate_success(
        self, conn, job_id: UUID, outcome: ValidatedReport
    ) -> JobOutcome:
        row = await conn.fetchrow(
            """
            SELECT id, content_hash
            FROM reports
            WHERE job_id = $1 AND deleted_at IS NULL
            ORDER BY created_at ASC
            LIMIT 1
            """,
            job_id,
        )
        if row is None or row["content_hash"] != outcome.content_hash:
            raise ArtifactStateError("succeeded job has no matching report outcome")
        return JobOutcome.SUCCEEDED

    async def _build_payload(
        self, context: PublicationContext, outcome: ValidatedReport
    ) -> dict[str, object]:
        """Menulis laporan, signal, dan tag kontribusi dalam transaksi terkunci."""

        conn = context.conn
        report_id = context.report_id
        signal_id = uuid4()
        now = context.now
        await conn.execute(
            """
            INSERT INTO reports
                (id, tenant_id, user_id, paper_id, job_id,
                 content_markdown, content_hash, status, generated_at,
                 created_at, updated_at, version)
            VALUES ($1, $2, $3, $4, $5, $6, $7, 'report_ready',
                    $8, $8, $8, 1)
            """,
            report_id,
            outcome.tenant_id,
            outcome.user_id,
            outcome.paper_id,
            context.job.id,
            outcome.content_markdown,
            outcome.content_hash,
            now,
        )
        await conn.execute(
            """
            INSERT INTO report_signals
                (id, tenant_id, user_id, report_id, schema_version,
                 signal_json, signal_hash, created_at, updated_at, version)
            VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7, $8, $8, 1)
            """,
            signal_id,
            outcome.tenant_id,
            outcome.user_id,
            report_id,
            outcome.signal.schema_version,
            json.dumps(outcome.signal_json, ensure_ascii=False),
            outcome.signal_hash,
            now,
        )
        for tag in outcome.tags:
            await conn.execute(
                """
                INSERT INTO report_contribution_tags
                    (id, tenant_id, user_id, report_id, dimension,
                     tag_code, created_at, updated_at, version)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $7, 1)
                """,
                uuid4(),
                outcome.tenant_id,
                outcome.user_id,
                report_id,
                tag.dimension,
                tag.tag_code,
                now,
            )
        return {
            "outcome": JobOutcome.SUCCEEDED.value,
            "report_id": str(report_id),
            "signal_id": str(signal_id),
            "asset_refs": list(outcome.asset_refs),
        }
