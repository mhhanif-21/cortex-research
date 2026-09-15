"""Persistence port for versioned report generation and safe report reads."""

from __future__ import annotations

import os
import json
import base64
import binascii
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Optional, Protocol
from uuid import UUID, uuid4

from contracts.api.v1.report_pipeline import (
    PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
    ReportArtifactRead,
    ReportGenerationSubmission,
    ReportListItem,
    ReportPage,
    ReportPipelineStatus,
)


V2_REPORT_JOB_TYPE = "report_generation_v2"
DEFAULT_MAX_ATTEMPTS_PER_DAY = 3


def get_max_attempts_per_day() -> int:
    raw = os.getenv("REPORT_MAX_ATTEMPTS_PER_DAY")
    if raw is not None and raw.strip():
        try:
            val = int(raw.strip())
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_MAX_ATTEMPTS_PER_DAY


class ReportPipelineNotFoundError(ValueError):
    """The scoped report, paper, or generation job does not exist."""


class ReportPipelineConflictError(ValueError):
    """The paper cannot accept another report generation job right now."""


class InvalidReportCursorError(ValueError):
    """The report list cursor is malformed or no longer valid."""


class PrivateAssetGateway(Protocol):
    """Storage operations allowed only after a tenant-scoped manifest lookup."""

    async def signed_read_url(self, object_key: str) -> str:
        """Return one short-lived URL for an authorized private object."""

    async def delete_objects(self, object_keys: tuple[str, ...]) -> None:
        """Delete only reconciled private object keys."""


def report_business_key(pipeline_version: str, paper_id: UUID) -> str:
    """Version-bound idempotency key namespace used by the shared job queue."""

    return f"report:{pipeline_version}:{paper_id}"


class ReportPipelineRepository(ABC):
    @abstractmethod
    async def submit(
        self,
        *,
        tenant_id: str,
        user_id: str,
        paper_id: UUID,
        pipeline_version: str,
        idempotency_key: str,
        correlation_id: UUID,
    ) -> ReportGenerationSubmission:
        pass

    @abstractmethod
    async def get_status(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportPipelineStatus:
        pass

    @abstractmethod
    async def get_report(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportArtifactRead:
        pass

    @abstractmethod
    async def list_reports(
        self, *, tenant_id: str, user_id: str, cursor: str | None, page_size: int,
        keyword: str | None = None, contribution_type: str | None = None,
        min_rating: int | None = None, category: str | None = None,
        generated_from: datetime | None = None, generated_to: datetime | None = None,
    ) -> ReportPage:
        pass

    @abstractmethod
    async def delete_report(self, *, tenant_id: str, user_id: str, report_id: UUID) -> None:
        """Delete one scoped report and its database dependents."""
        pass

    @abstractmethod
    async def rate_report(self, *, tenant_id: str, user_id: str, report_id: UUID, score: int) -> int:
        """Persist an idempotent score in the inclusive 1..10 range."""
        pass

    @abstractmethod
    async def get_asset_redirect(
        self, *, tenant_id: str, user_id: str, report_id: UUID, asset_id: UUID
    ) -> str:
        """Resolve one authorized private asset to a bounded signed URL."""
        pass

    @abstractmethod
    async def retry_job(
        self, *, tenant_id: str, user_id: str, job_id: UUID, correlation_id: UUID | None = None
    ) -> ReportPipelineStatus:
        """Trigger immediate retry for an eligible retryable job."""
        pass

class InMemoryReportPipelineRepository(ReportPipelineRepository):
    """Deterministic local/test adapter; production is bound to Asyncpg at startup."""

    def __init__(self) -> None:
        self._submissions: dict[tuple[str, str, UUID, str, str], ReportGenerationSubmission] = {}
        self._statuses: dict[tuple[str, str, UUID], ReportPipelineStatus] = {}
        self._reports: dict[tuple[str, str, UUID], ReportArtifactRead] = {}

    async def submit(
        self,
        *,
        tenant_id: str,
        user_id: str,
        paper_id: UUID,
        pipeline_version: str,
        idempotency_key: str,
        correlation_id: UUID,
    ) -> ReportGenerationSubmission:
        key = (tenant_id, user_id, paper_id, pipeline_version, idempotency_key)
        existing = self._submissions.get(key)
        if existing is not None:
            return existing
        created = ReportGenerationSubmission(
            job_id=uuid4(),
            paper_id=paper_id,
            pipeline_version=pipeline_version,
            status="queued",
            idempotency_key=idempotency_key,
        )
        self._submissions[key] = created
        self._statuses[(tenant_id, user_id, created.job_id)] = ReportPipelineStatus(
            job_id=created.job_id,
            paper_id=paper_id,
            pipeline_version=pipeline_version,
            status="queued",
            attempts_today=0,
            max_attempts_per_day=3,
            can_retry_now=False,
            updated_at=datetime.now(timezone.utc),
        )
        return created

    async def retry_job(
        self, *, tenant_id: str, user_id: str, job_id: UUID, correlation_id: UUID | None = None
    ) -> ReportPipelineStatus:
        status = self._statuses.get((tenant_id, user_id, job_id))
        if status is None:
            raise ReportPipelineNotFoundError("report generation job not found")
        updated = ReportPipelineStatus(
            job_id=status.job_id,
            paper_id=status.paper_id,
            pipeline_version=status.pipeline_version,
            status="queued",
            report_id=status.report_id,
            attempts_today=status.attempts_today,
            max_attempts_per_day=3,
            can_retry_now=False,
            updated_at=datetime.now(timezone.utc),
        )
        self._statuses[(tenant_id, user_id, job_id)] = updated
        return updated

    async def get_status(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportPipelineStatus:
        result = self._statuses.get((tenant_id, user_id, report_id))
        if result is None:
            raise ReportPipelineNotFoundError("report generation job not found")
        return result

    async def get_report(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportArtifactRead:
        result = self._reports.get((tenant_id, user_id, report_id))
        if result is None:
            raise ReportPipelineNotFoundError("report not found")
        return result

    async def list_reports(
        self, *, tenant_id: str, user_id: str, cursor: str | None, page_size: int,
        keyword: str | None = None, contribution_type: str | None = None, min_rating: int | None = None,
        category: str | None = None, generated_from: datetime | None = None, generated_to: datetime | None = None,
    ) -> ReportPage:
        cursor_value = decode_report_cursor(cursor)
        reports = [
            report
            for (report_tenant, report_user, _), report in self._reports.items()
            if report_tenant == tenant_id and report_user == user_id
        ]
        if keyword:
            needle = keyword.casefold()
            reports = [report for report in reports if needle in report.markdown_content.casefold()]
        reports.sort(key=lambda item: (item.generated_at, item.report_id), reverse=True)
        if cursor_value is not None:
            reports = [
                report
                for report in reports
                if (report.generated_at, report.report_id) < cursor_value
            ]

        has_more = len(reports) > page_size
        selected = reports[:page_size]
        items = [
            ReportListItem(
                id=report.report_id,
                paper_id=report.paper_id,
                status="report_ready",
                content_markdown=report.markdown_content,
                title=_report_title(report.markdown_content),
                generated_at=report.generated_at,
                version=1,
            )
            for report in selected
        ]
        next_cursor = None
        if has_more and selected:
            last = selected[-1]
            next_cursor = encode_report_cursor(last.generated_at, last.report_id)
        return ReportPage(items=items, next_cursor=next_cursor)

    def publish_for_test(
        self, *, tenant_id: str, user_id: str, report: ReportArtifactRead, job_id: UUID
    ) -> None:
        """Test-only bridge that simulates the worker's committed publication event."""

        self._reports[(tenant_id, user_id, report.report_id)] = report
        self._statuses[(tenant_id, user_id, job_id)] = ReportPipelineStatus(
            job_id=job_id,
            paper_id=report.paper_id,
            pipeline_version=report.pipeline_version,
            status="succeeded",
            report_id=report.report_id,
            updated_at=report.generated_at,
        )

    async def delete_report(self, *, tenant_id: str, user_id: str, report_id: UUID) -> None:
        if self._reports.pop((tenant_id, user_id, report_id), None) is None:
            raise ReportPipelineNotFoundError("report not found")

    async def rate_report(self, *, tenant_id: str, user_id: str, report_id: UUID, score: int) -> int:
        if not 1 <= score <= 10:
            raise ValueError("rating must be between 1 and 10")
        if (tenant_id, user_id, report_id) not in self._reports:
            raise ReportPipelineNotFoundError("report not found")
        return score

    async def get_asset_redirect(
        self, *, tenant_id: str, user_id: str, report_id: UUID, asset_id: UUID
    ) -> str:
        raise ReportPipelineNotFoundError("report asset not found")


class AsyncpgReportPipelineRepository(ReportPipelineRepository):
    """Supabase/PostgreSQL adapter for Core's v2 submission/read surface."""

    def __init__(self, pool, asset_gateway: PrivateAssetGateway | None = None) -> None:
        self._pool = pool
        self._asset_gateway = asset_gateway

    async def submit(
        self,
        *,
        tenant_id: str,
        user_id: str,
        paper_id: UUID,
        pipeline_version: str,
        idempotency_key: str,
        correlation_id: UUID,
    ) -> ReportGenerationSubmission:
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)
        business_key = report_business_key(pipeline_version, paper_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                paper = await conn.fetchrow(
                    """
                    SELECT id, status
                    FROM papers
                    WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                    FOR UPDATE
                    """,
                    paper_id, tenant_uuid, user_uuid,
                )
                if paper is None:
                    raise ReportPipelineNotFoundError("paper not found")

                existing = await conn.fetchrow(
                    """
                    SELECT job_id, status
                    FROM job_queue
                    WHERE user_id = $1 AND job_type = $2
                      AND business_key = $3 AND idempotency_key = $4
                    FOR UPDATE
                    """,
                    user_uuid, V2_REPORT_JOB_TYPE, business_key, idempotency_key,
                )
                if existing is not None:
                    return ReportGenerationSubmission(
                        job_id=existing["job_id"], paper_id=paper_id,
                        pipeline_version=pipeline_version,
                        status=_public_job_status(str(existing["status"])),
                        idempotency_key=idempotency_key,
                    )

                paper_status = str(paper["status"])
                if paper_status == "processing":
                    raise ReportPipelineConflictError("paper report generation is already in progress")
                if paper_status == "report_ready":
                    raise ReportPipelineConflictError("paper already has a committed report")
                if paper_status not in {"accepted", "deferred", "report_failed"}:
                    raise ReportPipelineConflictError(
                        f"paper status {paper_status} is not eligible for report generation"
                    )

                await conn.execute(
                    """
                    UPDATE papers
                    SET status = 'processing', updated_at = now(), version = version + 1
                    WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                    """,
                    paper_id, tenant_uuid, user_uuid,
                )

                job_id = uuid4()
                row = await conn.fetchrow(
                    """
                    INSERT INTO job_queue
                        (job_id, tenant_id, user_id, job_type, business_key,
                         idempotency_key, contract_version, status, priority,
                         correlation_id, created_at, updated_at, version)
                    VALUES ($1, $2, $3, 'report_generation_v2', $4, $5, '2.0',
                            'queued', 0, $6, now(), now(), 1)
                    ON CONFLICT (user_id, job_type, business_key, idempotency_key)
                    DO UPDATE SET updated_at = job_queue.updated_at
                    RETURNING job_id, status
                    """,
                    job_id, tenant_uuid, user_uuid, business_key, idempotency_key, correlation_id,
                )
        return ReportGenerationSubmission(
            job_id=row["job_id"], paper_id=paper_id, pipeline_version=pipeline_version,
            status=_public_job_status(str(row["status"])), idempotency_key=idempotency_key,
        )

    async def get_status(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportPipelineStatus:
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)
        now = datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT j.job_id, j.business_key, j.status, j.error_reason, j.next_attempt_at,
                       j.updated_at, j.attempt_count, r.id AS report_id,
                       COALESCE(r.paper_id, p.id) AS paper_id, r.pipeline_version,
                       p.title AS paper_title, p.authors AS paper_authors,
                       (SELECT count(*) FROM job_attempts a
                        WHERE a.job_id = j.job_id
                          AND a.started_at >= $4
                          AND a.started_at < $5) AS attempts_today
                FROM job_queue j
                LEFT JOIN reports r ON r.job_id = j.job_id AND r.deleted_at IS NULL
                LEFT JOIN papers p ON (
                    (r.paper_id IS NOT NULL AND p.id = r.paper_id)
                    OR (r.paper_id IS NULL AND j.business_key LIKE 'report:html_single_paper_v2:%' AND p.id = substring(j.business_key from 29)::uuid)
                )
                WHERE j.job_id = $1 AND j.tenant_id = $2 AND j.user_id = $3
                """,
                report_id, tenant_uuid, user_uuid, day_start, day_end,
            )
        if row is None or row["pipeline_version"] not in {None, PIPELINE_VERSION_HTML_SINGLE_PAPER_V2}:
            raise ReportPipelineNotFoundError("report generation job not found")
        paper_id = row["paper_id"]
        if paper_id is None:
            try:
                paper_id = UUID(str(row["business_key"]).rsplit(":", 1)[-1])
            except (AttributeError, ValueError) as exc:
                raise ReportPipelineNotFoundError("report generation job is invalid") from exc

        raw_status = str(row["status"])
        public_status = _public_job_status(raw_status)
        attempts_today = int(row["attempts_today"] or 0)
        max_attempts_per_day = get_max_attempts_per_day()
        can_retry_now = (raw_status == "retryable" and attempts_today < max_attempts_per_day)

        return ReportPipelineStatus(
            job_id=row["job_id"],
            paper_id=paper_id,
            pipeline_version=PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
            status=public_status,
            report_id=row["report_id"],
            failure_code=_public_failure_code(row["error_reason"]),
            next_attempt_at=row["next_attempt_at"],
            attempts_today=attempts_today,
            max_attempts_per_day=max_attempts_per_day,
            can_retry_now=can_retry_now,
            error_reason=row["error_reason"],
            updated_at=row["updated_at"],
            paper_title=str(row["paper_title"]) if row["paper_title"] else None,
            paper_authors=_string_list(row["paper_authors"]) if row["paper_authors"] else None,
        )

    async def retry_job(
        self, *, tenant_id: str, user_id: str, job_id: UUID, correlation_id: UUID | None = None
    ) -> ReportPipelineStatus:
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)
        now = datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                job = await conn.fetchrow(
                    """
                    SELECT job_id, business_key, status, error_reason
                    FROM job_queue
                    WHERE job_id = $1 AND tenant_id = $2 AND user_id = $3
                    FOR UPDATE
                    """,
                    job_id, tenant_uuid, user_uuid,
                )
                if job is None:
                    raise ReportPipelineNotFoundError("job not found")

                if str(job["status"]) != "retryable":
                    raise ReportPipelineConflictError(f"job with status '{job['status']}' cannot be retried now")

                attempts_today = await conn.fetchval(
                    """
                    SELECT count(*) FROM job_attempts
                    WHERE job_id = $1 AND started_at >= $2 AND started_at < $3
                    """,
                    job_id, day_start, day_end,
                )
                max_attempts = get_max_attempts_per_day()
                if int(attempts_today or 0) >= max_attempts:
                    raise ReportPipelineConflictError("maximum attempts per day reached for this job")

                await conn.execute(
                    """
                    UPDATE job_queue
                    SET status = 'queued',
                        next_attempt_at = now(),
                        updated_at = now(),
                        version = version + 1
                    WHERE job_id = $1
                    """,
                    job_id,
                )
                await conn.execute(
                    """
                    INSERT INTO job_events (id, job_id, event_type, payload, correlation_id, created_at, updated_at)
                    VALUES ($1, $2, 'job_manual_retry', '{"action": "retry_now"}'::jsonb, $3, now(), now())
                    """,
                    uuid4(), job_id, correlation_id,
                )
        return await self.get_status(tenant_id=tenant_id, user_id=user_id, report_id=job_id)

    async def get_report(
        self, *, tenant_id: str, user_id: str, report_id: UUID
    ) -> ReportArtifactRead:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT r.id, r.paper_id, r.pipeline_version, r.content_markdown, r.generated_at,
                       a.rendered_html, a.rendered_html_hash, a.signal_json
                FROM reports r JOIN report_pipeline_artifacts a ON a.report_id = r.id
                WHERE r.id = $1 AND r.tenant_id = $2 AND r.user_id = $3
                  AND r.deleted_at IS NULL AND r.status = 'report_ready'
                  AND r.pipeline_version = $4
                """,
                report_id, UUID(tenant_id), UUID(user_id), PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
            )
        if row is None:
            raise ReportPipelineNotFoundError("report not found")
        signal = row["signal_json"]
        if isinstance(signal, str):
            signal = json.loads(signal)
        return ReportArtifactRead(
            report_id=row["id"], paper_id=row["paper_id"],
            pipeline_version=row["pipeline_version"], markdown_content=row["content_markdown"],
            html_content=row["rendered_html"], rendered_html_hash=row["rendered_html_hash"],
            signal=signal if isinstance(signal, dict) else {}, generated_at=row["generated_at"],
        )

    async def list_reports(
        self, *, tenant_id: str, user_id: str, cursor: str | None, page_size: int,
        keyword: str | None = None, contribution_type: str | None = None, min_rating: int | None = None,
        category: str | None = None, generated_from: datetime | None = None,
        generated_to: datetime | None = None,
    ) -> ReportPage:
        cursor_value = decode_report_cursor(cursor)
        tenant_uuid = UUID(tenant_id)
        user_uuid = UUID(user_id)

        query = """
            SELECT r.id, r.paper_id, r.status, r.content_markdown,
                   r.generated_at, r.version,
                   p.title, COALESCE(p.authors, '[]'::jsonb) AS authors,
                   COALESCE((
                       SELECT array_agg(ct.tag_code ORDER BY ct.tag_code)
                       FROM report_contribution_tags ct
                       WHERE ct.report_id = r.id AND ct.dimension = 'category'
                   ), ARRAY[]::text[]) AS categories,
                   COALESCE((
                       SELECT array_agg(ct.tag_code ORDER BY ct.tag_code)
                       FROM report_contribution_tags ct
                       WHERE ct.report_id = r.id AND ct.dimension = 'relevance'
                   ), ARRAY[]::text[]) AS relevance_tags,
                   COALESCE((
                       SELECT array_agg(ct.tag_code ORDER BY ct.tag_code)
                       FROM report_contribution_tags ct
                       WHERE ct.report_id = r.id AND ct.dimension = 'contribution_type'
                   ), ARRAY[]::text[]) AS contribution_types,
                   (SELECT rt.score FROM ratings rt WHERE rt.report_id = r.id AND rt.user_id = $2) AS rating,
                   COALESCE(
                       array_agg(rs.id ORDER BY rs.created_at)
                       FILTER (WHERE rs.id IS NOT NULL),
                       ARRAY[]::uuid[]
                   ) AS signal_refs
            FROM reports r
            JOIN papers p ON p.id = r.paper_id AND p.tenant_id = r.tenant_id AND p.user_id = r.user_id
            JOIN report_pipeline_artifacts a ON a.report_id = r.id
            LEFT JOIN report_signals rs ON rs.report_id = r.id
            WHERE r.tenant_id = $1 AND r.user_id = $2
              AND r.deleted_at IS NULL
              AND r.status = 'report_ready'
              AND r.pipeline_version = $3
              AND r.content_markdown IS NOT NULL
        """
        args: list[object] = [tenant_uuid, user_uuid, PIPELINE_VERSION_HTML_SINGLE_PAPER_V2]
        if keyword:
            query += f" AND r.content_markdown ILIKE ${len(args)+1}\n"; args.append(f"%{keyword.strip()}%")
        if contribution_type:
            query += f" AND EXISTS (SELECT 1 FROM report_contribution_tags ct WHERE ct.report_id=r.id AND ct.dimension='contribution_type' AND ct.tag_code=${len(args)+1})\n"; args.append(contribution_type)
        if category:
            query += f" AND EXISTS (SELECT 1 FROM report_contribution_tags ct WHERE ct.report_id=r.id AND ct.dimension='category' AND ct.tag_code=${len(args)+1})\n"; args.append(category)
        if min_rating is not None:
            query += f" AND EXISTS (SELECT 1 FROM ratings rt WHERE rt.report_id=r.id AND rt.user_id=$2 AND rt.score >= ${len(args)+1})\n"; args.append(min_rating)
        if generated_from is not None:
            query += f" AND r.generated_at >= ${len(args)+1}\n"; args.append(generated_from)
        if generated_to is not None:
            query += f" AND r.generated_at <= ${len(args)+1}\n"; args.append(generated_to)
        if cursor_value is not None:
            query += f" AND (r.generated_at, r.id) < (${len(args)+1}, ${len(args)+2})\n"
            args.extend([cursor_value[0], cursor_value[1]])
        limit_position = len(args) + 1
        query += f" GROUP BY r.id, p.id ORDER BY r.generated_at DESC, r.id DESC LIMIT ${limit_position}"
        args.append(page_size + 1)

        async with self._pool.acquire() as conn:
            rows = await conn.fetch(query, *args)

        has_more = len(rows) > page_size
        selected = rows[:page_size]
        items = [
            ReportListItem(
                id=row["id"],
                paper_id=row["paper_id"],
                status=str(row["status"]),
                content_markdown=row["content_markdown"],
                signal_refs=list(row["signal_refs"] or []),
                title=str(row["title"]),
                authors=_string_list(row["authors"]),
                categories=_string_list(row["categories"]),
                relevance_tags=_string_list(row["relevance_tags"]),
                contribution_types=_string_list(row["contribution_types"]),
                rating=int(row["rating"]) if row["rating"] is not None else None,
                generated_at=row["generated_at"],
                version=row["version"] or 1,
            )
            for row in selected
        ]
        next_cursor = None
        if has_more and selected:
            last = selected[-1]
            next_cursor = encode_report_cursor(last["generated_at"], last["id"])
        return ReportPage(items=items, next_cursor=next_cursor)

    async def delete_report(self, *, tenant_id: str, user_id: str, report_id: UUID) -> None:
        """Tombstone a report then delete only its unreferenced private objects."""
        tenant, user = UUID(tenant_id), UUID(user_id)
        object_keys: tuple[str, ...] = ()
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                found = await conn.fetchval("SELECT EXISTS(SELECT 1 FROM reports WHERE id=$1 AND tenant_id=$2 AND user_id=$3 FOR UPDATE)", report_id, tenant, user)
                if not found:
                    raise ReportPipelineNotFoundError("report not found")
                rows = await conn.fetch(
                    "SELECT object_key FROM report_private_assets WHERE report_id=$1 AND tenant_id=$2 AND user_id=$3 AND purged_at IS NULL",
                    report_id, tenant, user,
                )
                object_keys = tuple(str(row["object_key"]) for row in rows)
                active = await conn.fetchval("SELECT deleted_at IS NULL FROM reports WHERE id=$1", report_id)
                if active:
                    for table in ("ratings", "report_contribution_tags", "compressed_signals", "report_signals", "report_pipeline_artifacts"):
                        await conn.execute(f"DELETE FROM {table} WHERE report_id=$1", report_id)
                    await conn.execute("UPDATE reports SET deleted_at=now(), updated_at=now(), version=version+1 WHERE id=$1 AND tenant_id=$2 AND user_id=$3", report_id, tenant, user)
                    await conn.execute("UPDATE report_private_assets SET deleted_at=COALESCE(deleted_at, now()) WHERE report_id=$1 AND tenant_id=$2 AND user_id=$3", report_id, tenant, user)
        await self._reconcile_object_keys(tenant, user, report_id, object_keys)

    async def get_asset_redirect(
        self, *, tenant_id: str, user_id: str, report_id: UUID, asset_id: UUID
    ) -> str:
        """Sign only an active asset belonging to the caller's report scope."""

        if self._asset_gateway is None:
            raise ReportPipelineNotFoundError("report asset not found")
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT a.object_key FROM report_private_assets a
                JOIN reports r ON r.id = a.report_id
                WHERE a.id=$1 AND a.report_id=$2 AND a.tenant_id=$3 AND a.user_id=$4
                  AND a.deleted_at IS NULL AND a.purged_at IS NULL AND r.deleted_at IS NULL
                """,
                asset_id, report_id, UUID(tenant_id), UUID(user_id),
            )
        if row is None:
            raise ReportPipelineNotFoundError("report asset not found")
        return await self._asset_gateway.signed_read_url(str(row["object_key"]))

    async def reconcile_deleted_assets(self, *, limit: int = 100) -> int:
        """Retry object cleanup while preserving tombstones when Storage is unavailable."""

        if self._asset_gateway is None:
            return 0
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT report_id, tenant_id, user_id, object_key FROM report_private_assets WHERE deleted_at IS NOT NULL AND purged_at IS NULL ORDER BY deleted_at LIMIT $1",
                limit,
            )
        reconciled = 0
        for row in rows:
            if await self._reconcile_object_keys(
                row["tenant_id"], row["user_id"], row["report_id"], (str(row["object_key"]),)
            ):
                reconciled += 1
        return reconciled

    async def _reconcile_object_keys(
        self, tenant: UUID, user: UUID, report_id: UUID, object_keys: tuple[str, ...]
    ) -> bool:
        if not object_keys or self._asset_gateway is None:
            return False
        try:
            await self._asset_gateway.delete_objects(object_keys)
        except Exception:
            return False
        async with self._pool.acquire() as conn:
            await conn.execute(
                "UPDATE report_private_assets SET purged_at=now() WHERE report_id=$1 AND tenant_id=$2 AND user_id=$3 AND object_key = ANY($4::text[]) AND deleted_at IS NOT NULL",
                report_id, tenant, user, list(object_keys),
            )
        return True

    async def rate_report(self, *, tenant_id: str, user_id: str, report_id: UUID, score: int) -> int:
        """Upsert the sole rating row; a repeated score is idempotent."""
        if not 1 <= score <= 10:
            raise ValueError("rating must be between 1 and 10")
        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                found = await conn.fetchval("SELECT EXISTS(SELECT 1 FROM reports WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND deleted_at IS NULL)", report_id, tenant, user)
                if not found:
                    raise ReportPipelineNotFoundError("report not found")
                row = await conn.fetchrow("INSERT INTO ratings(id,tenant_id,user_id,report_id,score) VALUES($1,$2,$3,$4,$5) ON CONFLICT (user_id,report_id) DO UPDATE SET score=EXCLUDED.score,updated_at=now(),version=ratings.version+1 RETURNING score", uuid4(), tenant, user, report_id, score)
                return int(row["score"])


def _report_title(markdown: str) -> str:
    """Extract the persisted report title without inventing presentation metadata."""

    for line in markdown.splitlines():
        candidate = line.strip()
        if candidate.startswith("# ") and candidate[2:].strip():
            return candidate[2:].strip()
    return "Untitled report"


def _string_list(value: object) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _public_job_status(status: str) -> str:
    if status == "running":
        return "running"
    if status == "succeeded":
        return "succeeded"
    if status == "retryable":
        return "retryable"
    if status in {"failed", "cancelled"}:
        return "failed"
    return "queued"


def _public_failure_code(value: object) -> str | None:
    if not value:
        return None
    allowed = {
        "FULL_TEXT_HTML_UNAVAILABLE",
        "SOURCE_NORMALIZATION_FAILED",
        "SOURCE_REJECTED",
        "SOURCE_UNAVAILABLE",
        "PROVIDER_UNAVAILABLE",
        "PROVIDER_BUDGET_EXHAUSTED",
        "PROVIDER_TIMEOUT",
        "PROVIDER_AUTH",
        "PROVIDER_CREDENTIAL_UNAVAILABLE",
        "PROVIDER_APPROVAL_DENIED",
        "PROVIDER_REQUEST_INVALID",
        "PROVIDER_INPUT_TOO_LARGE",
        "MODEL_ROUTE_INVALID",
        "SCHEMA_INVALID",
        "VALIDATION_ERROR",
        "REPORT_QUALITY_FAILED",
        "PIPELINE_VERSION_INCOMPATIBLE",
        "UNKNOWN_FAILURE",
        "DEADLINE_EXCEEDED",
    }
    str_val = str(value)
    return str_val if str_val in allowed else "UNKNOWN_FAILURE"


_report_pipeline_repo: ReportPipelineRepository = InMemoryReportPipelineRepository()


def encode_report_cursor(generated_at: datetime, report_id: UUID) -> str:
    """Encode the stable `(generated_at, id)` keyset position."""

    payload = json.dumps(
        {
            "v": 1,
            "generated_at": generated_at.astimezone(timezone.utc).isoformat(),
            "id": str(report_id),
        },
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_report_cursor(value: str | None) -> tuple[datetime, UUID] | None:
    """Decode and validate a report list cursor without accepting SQL fragments."""

    if value is None:
        return None
    if not value or len(value) > 512:
        raise InvalidReportCursorError("invalid report cursor")
    try:
        padding = "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode((value + padding).encode("ascii")))
        if payload.get("v") != 1:
            raise ValueError("unsupported cursor version")
        generated_at = datetime.fromisoformat(str(payload["generated_at"]))
        if generated_at.tzinfo is None:
            raise ValueError("cursor timestamp must include timezone")
        report_id = UUID(str(payload["id"]))
    except (
        AttributeError,
        binascii.Error,
        UnicodeError,
        TypeError,
        ValueError,
        KeyError,
        json.JSONDecodeError,
    ) as exc:
        raise InvalidReportCursorError("invalid report cursor") from exc
    return generated_at.astimezone(timezone.utc), report_id


def get_report_pipeline_repo() -> ReportPipelineRepository:
    return _report_pipeline_repo


def set_report_pipeline_repo(repo: Optional[ReportPipelineRepository]) -> None:
    global _report_pipeline_repo
    _report_pipeline_repo = repo if repo is not None else InMemoryReportPipelineRepository()


async def configure_report_pipeline_repo_from_environment() -> object | None:
    """Bind the Core API to Supabase only when a runtime DATABASE_URL is present."""

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        return None
    import asyncpg

    pool = await asyncpg.create_pool(database_url, min_size=1, max_size=3)
    set_report_pipeline_repo(AsyncpgReportPipelineRepository(pool))
    return pool


__all__ = [
    "AsyncpgReportPipelineRepository",
    "InvalidReportCursorError",
    "InMemoryReportPipelineRepository",
    "ReportPipelineConflictError",
    "ReportPipelineNotFoundError",
    "ReportPipelineRepository",
    "V2_REPORT_JOB_TYPE",
    "configure_report_pipeline_repo_from_environment",
    "decode_report_cursor",
    "encode_report_cursor",
    "get_report_pipeline_repo",
    "report_business_key",
    "set_report_pipeline_repo",
]
