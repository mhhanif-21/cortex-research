"""Adaptor transaksi PostgreSQL untuk publikasi laporan v2 atomik."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4

from contracts.api.v1.report_pipeline import PIPELINE_VERSION_HTML_SINGLE_PAPER_V2
from compute_worker.domain.digests import sha256_json
from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.v2_report_checkpoint import V2_GRAPH_VERSION
from compute_worker.service.publication_transaction import (
    PublicationContext,
    PublicationMessages,
    PublicationTransactionSpec,
    run_publication_transaction,
)
from compute_worker.service.v2_report_models import (
    V2ArtifactStateError,
    V2ArtifactValidationError,
    V2ReportPublication,
)

_V2_MESSAGES = PublicationMessages(
    job_missing="job does not exist",
    job_scope="job scope does not match caller job",
    job_not_running="job is not running: {status}",
    job_terminal=None,
    lease_owner="worker does not own job lease",
    lease_expired="job lease is expired",
    paper_missing="paper does not exist",
    paper_scope="paper scope does not match publication",
    paper_status="paper is not processing: {status}",
    paper_update="paper status update did not affect exactly one row",
    job_update="job terminal update did not affect exactly one row",
)

_V2_SPEC = PublicationTransactionSpec(
    state_error=V2ArtifactStateError,
    messages=_V2_MESSAGES,
    accepted_paper_statuses=("processing",),
    close_attempt=True,
)


class V2ArtifactWriterRepository(Protocol):
    """Antarmuka penulis artefak laporan v2."""
    async def persist_success(
        self, publication: V2ReportPublication, job: Job, worker_id: str, now: datetime
    ) -> JobOutcome:
        """Publish all v2 artifacts in one database transaction."""

    async def uncommitted_assets(self, assets: tuple) -> tuple:
        """Mengembalikan hanya aset tanpa manifest tersimpan sebelum kompensasi upload."""


class AsyncpgV2ArtifactWriterRepository:
    """PostgreSQL adapter owning v2 report publication atomicity."""

    def __init__(self, pool) -> None:
        """Mengikat pool untuk operasi AsyncpgV2ArtifactWriterRepository."""
        self._pool = pool

    async def uncommitted_assets(self, assets: tuple) -> tuple:
        """Melindungi aset committed ketika pembatalan terjadi di sekitar commit transaksi."""
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT object_key FROM report_private_assets WHERE object_key=ANY($1::text[])",
                [asset.object_key for asset in assets],
            )
        committed = {row["object_key"] for row in rows}
        return tuple(asset for asset in assets if asset.object_key not in committed)

    async def persist_success(
        self, publication: V2ReportPublication, job: Job, worker_id: str, now: datetime
    ) -> JobOutcome:
        """Menulis artefak laporan v2 secara berhasil dalam satu transaksi database."""
        return await run_publication_transaction(
            self._pool,
            job=job,
            paper_id=publication.paper_id,
            worker_id=worker_id,
            now=now,
            spec=_V2_SPEC,
            duplicate_success=lambda conn, job_id: self._duplicate_success(
                conn, job_id, publication
            ),
            build_event_payload=lambda context: self._build_payload(context, publication),
        )

    async def _duplicate_success(
        self, conn, job_id: UUID, publication: V2ReportPublication
    ) -> JobOutcome:
        """Memverifikasi hasil sukses yang sudah tersimpan sebelum menerima publikasi ulang."""
        row = await conn.fetchrow(
            """
            SELECT r.content_hash, a.rendered_html_hash, a.pipeline_version
            FROM reports r JOIN report_pipeline_artifacts a ON a.report_id = r.id
            WHERE r.job_id = $1 AND r.deleted_at IS NULL
            """,
            job_id,
        )
        if publication.result.rendered_html is None:
            raise V2ArtifactValidationError("publication rendered HTML is missing")
        if (
            row is None
            or row["pipeline_version"] != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2
            or row["content_hash"] != publication.markdown_hash
            or row["rendered_html_hash"] != publication.result.rendered_html.content_hash
        ):
            raise V2ArtifactStateError("succeeded job has no matching v2 report outcome")
        return JobOutcome.SUCCEEDED

    async def _build_payload(
        self, context: PublicationContext, publication: V2ReportPublication
    ) -> dict[str, object]:
        """Menulis laporan v2 dan seluruh artefak versinya dalam transaksi terkunci."""

        publication.validate()
        payload = publication.artifact_payload()
        if publication.result.report is None or publication.result.rendered_html is None or publication.result.signal is None:
            raise V2ArtifactValidationError("publication final artifacts are incomplete")

        conn = context.conn
        report_id = publication.durable_report_id
        signal_id = uuid4()
        artifact_id = uuid4()
        now = context.now
        await conn.execute(
            """
            INSERT INTO reports
                (id, tenant_id, user_id, paper_id, job_id, pipeline_version,
                 content_markdown, content_hash, status, generated_at,
                 created_at, updated_at, version)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'report_ready',
                    $9, $9, $9, 1)
            """,
            report_id, publication.tenant_id, publication.user_id, publication.paper_id,
            context.job.id, PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
            publication.result.report.markdown_content, publication.markdown_hash, now,
        )
        await conn.execute(
            """
            INSERT INTO report_pipeline_artifacts
                (id, report_id, tenant_id, user_id, job_id, run_id,
                 pipeline_version, graph_version, source_hash,
                 normalized_paper_json, content_plan_json, structure_plan_json,
                 section_bodies_json, quality_result_json, provider_summary_json,
                 signal_json, checkpoint_json, provenance_json,
                 rendered_html, rendered_html_hash, created_at, updated_at, version)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9,
                    $10::jsonb, $11::jsonb, $12::jsonb, $13::jsonb, $14::jsonb,
                    $15::jsonb, $16::jsonb, $17::jsonb, $18::jsonb,
                    $19, $20, $21, $21, 1)
            """,
            artifact_id, report_id, publication.tenant_id, publication.user_id,
            context.job.id, publication.run_id, PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
            V2_GRAPH_VERSION, publication.paper.source_hash,
            *(
                json.dumps(payload[key], ensure_ascii=False, sort_keys=True)
                for key in (
                    "normalized_paper", "content_plan", "structure_plan", "section_bodies",
                    "quality_result", "provider_summary", "signal", "checkpoint", "provenance",
                )
            ),
            publication.result.rendered_html.html_content,
            publication.result.rendered_html.content_hash,
            now,
        )
        for asset in publication.private_assets():
            await conn.execute(
                """
                INSERT INTO report_private_assets
                    (id, report_id, tenant_id, user_id, visual_id, object_key,
                     source_hash, content_hash, content_type, content_length, created_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                ON CONFLICT (report_id, visual_id) DO NOTHING
                """,
                asset.asset_id, report_id, asset.tenant_id, asset.user_id, asset.visual_id,
                asset.object_key, asset.source_hash, asset.content_hash, asset.content_type,
                len(asset.payload), now,
            )
        signal_json = payload["signal"]
        await conn.execute(
            """
            INSERT INTO report_signals
                (id, tenant_id, user_id, report_id, schema_version, signal_json,
                 signal_hash, created_at, updated_at, version)
            VALUES ($1, $2, $3, $4, '2.0', $5::jsonb, $6, $7, $7, 1)
            """,
            signal_id, publication.tenant_id, publication.user_id, report_id,
            json.dumps(signal_json, ensure_ascii=False, sort_keys=True),
            sha256_json(signal_json), now,
        )
        return {
            "outcome": JobOutcome.SUCCEEDED.value,
            "report_id": str(report_id),
            "artifact_id": str(artifact_id),
            "pipeline_version": PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
            "rendered_html_hash": publication.result.rendered_html.content_hash,
        }
