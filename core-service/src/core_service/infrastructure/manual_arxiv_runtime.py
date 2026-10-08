"""Production manual-Arxiv command: live metadata plus one durable transaction."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from contracts.api.v1.manual_arxiv import ManualArxivPreviewResponse

from contracts.arxiv import (
    ALLOWED_CATEGORIES,
    ArxivLiveMetadataAdapter,
    ArxivMetadata,
    ArxivNotFoundError,
    ArxivReference,
    ManualArxivError,
    WithdrawnConfirmationRequired,
    parse_arxiv_reference,
)
from core_service.infrastructure.report_format_settings import resolve_pipeline_version


class ManualArxivResult(BaseModel):
    outcome: str
    paper_id: UUID | None = None
    job_id: UUID | None = None
    report_id: UUID | None = None
    resolved_revision: str
    status: str


def _normalize_public_status(status: str) -> str:
    if status == "running":
        return "running"
    if status == "succeeded":
        return "succeeded"
    if status in {"failed", "cancelled"}:
        return "failed"
    return "queued"

class AsyncpgManualArxivRepository:
    def __init__(self, pool: Any, daily_limit: int) -> None:
        if not 1 <= daily_limit <= 100:
            raise ValueError("MANUAL_REPORT_DAILY_QUOTA must be 1..100")
        self._pool, self._daily_limit = pool, daily_limit
    async def submit(self, *, tenant_id: str, user_id: str, metadata: ArxivMetadata, idempotency_key: str, pipeline_version: str | None, correlation_id: UUID) -> ManualArxivResult:
        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1), hashtext($2))",
                    str(tenant),
                    str(user),
                )
                pipeline_version = await resolve_pipeline_version(
                    conn, tenant, user, pipeline_version
                )
                existing = await conn.fetchrow("""
                    SELECT p.id,
                           (SELECT r.id FROM reports r
                            WHERE r.paper_id=p.id AND r.status='report_ready' AND r.deleted_at IS NULL
                              AND r.pipeline_version=$5
                            LIMIT 1) AS report_id
                    FROM papers p
                    WHERE p.tenant_id=$1 AND p.user_id=$2 AND p.arxiv_id=$3 AND p.source_revision=$4
                    FOR UPDATE
                """, tenant,user,metadata.identifier,metadata.revision,pipeline_version)
                if existing and existing["report_id"]:
                    return ManualArxivResult(outcome="redirect", paper_id=existing["id"], report_id=existing["report_id"], resolved_revision=metadata.revision, status="report_ready")
                if existing:
                    active = await conn.fetchrow("SELECT job_id,status FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type='report_generation_v2' AND business_key=$3 AND status IN ('queued','running','retryable') ORDER BY created_at DESC LIMIT 1 FOR UPDATE", tenant,user,f"report:{pipeline_version}:{existing['id']}")
                    if active is not None:
                        return ManualArxivResult(outcome="queued",paper_id=existing["id"],job_id=active["job_id"],resolved_revision=metadata.revision,status=_normalize_public_status(str(active["status"])))
                if metadata.withdrawn:
                    raise WithdrawnConfirmationRequired("withdrawn paper requires explicit confirmation")
                paper_id = existing["id"] if existing else uuid4()
                if not existing:
                    from .translator import translate_abstracts
                    translated = await translate_abstracts([metadata.abstract_en])
                    abstract_id = translated[0] if translated else None
                    translation_status = "azure_translate" if abstract_id else "translation_pending"
                    await conn.execute("""INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,abstract_id,translation_status,published_at,status,abstract_hash) VALUES($1,$2,$3,$4,$5,$6,$7::jsonb,$8,$9,$10,$11,'pending_triage',$12)""", paper_id,tenant,user,metadata.identifier,metadata.revision,metadata.title,json.dumps(metadata.authors),metadata.abstract_en,abstract_id,translation_status,metadata.published_at,"sha256:"+hashlib.sha256(metadata.abstract_en.encode()).hexdigest())
                    if not abstract_id:
                        await conn.execute("""INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status,correlation_id) VALUES($1,$2,$3,'translation_batch',$4,'initial','core.v1','queued',$5) ON CONFLICT(user_id,job_type,business_key,idempotency_key) DO NOTHING""", uuid4(),tenant,user,f"paper:{paper_id}",correlation_id)
                used = await conn.fetchval("SELECT COALESCE(sum(units),0) FROM quota_usage_log WHERE tenant_id=$1 AND user_id=$2 AND capability='manual-report-generation' AND period_start=CURRENT_DATE",tenant,user)
                deferred = int(used or 0) >= self._daily_limit
                status, action, source = ("deferred","defer","manual_arxiv_quota_deferred") if deferred else ("processing","accept","manual_arxiv_implicit_accept")
                await conn.execute("UPDATE papers SET status=$1::paper_status,updated_at=now(),version=version+1 WHERE id=$2 AND tenant_id=$3 AND user_id=$4",status,paper_id,tenant,user)
                await conn.execute("""INSERT INTO triage_decisions(id,tenant_id,user_id,paper_id,action,interest_score,score_source,client_mutation_id) VALUES($1,$2,$3,$4,$5,8,$6,$7) ON CONFLICT(user_id,client_mutation_id) DO NOTHING""",uuid4(),tenant,user,paper_id,action,source,idempotency_key)
                await conn.execute("""INSERT INTO audit_log(id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id) VALUES($1,$2,$3,'manual_arxiv_submitted','paper',$4,$5,$6::jsonb,$7)""",uuid4(),tenant,user,str(paper_id),action,json.dumps({"arxiv_id":metadata.identifier,"revision":metadata.revision}),correlation_id)
                if deferred:
                    return ManualArxivResult(outcome="deferred",paper_id=paper_id,resolved_revision=metadata.revision,status="deferred")
                job_id=uuid4(); key=f"report:{pipeline_version}:{paper_id}"
                row=await conn.fetchrow("""INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status,correlation_id) VALUES($1,$2,$3,'report_generation_v2',$4,$5,'core.v1','queued',$6) ON CONFLICT(user_id,job_type,business_key,idempotency_key) DO UPDATE SET updated_at=job_queue.updated_at RETURNING job_id""",job_id,tenant,user,key,idempotency_key,correlation_id)
                await conn.execute("INSERT INTO quota_usage_log(id,tenant_id,user_id,capability,provider,period_start,units,correlation_id) VALUES($1,$2,$3,'manual-report-generation','gemini',CURRENT_DATE,1,$4)",uuid4(),tenant,user,correlation_id)
                return ManualArxivResult(outcome="queued",paper_id=paper_id,job_id=row["job_id"],resolved_revision=metadata.revision,status="queued")

    async def find_existing(self, *, tenant_id: str, user_id: str, identifier: str, revision: str, pipeline_version: str | None = None) -> dict[str, Any] | None:
        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            pipeline_version = await resolve_pipeline_version(
                conn, tenant, user, pipeline_version
            )
            row = await conn.fetchrow("""
                SELECT p.id AS paper_id, p.status::text AS paper_status,
                       (SELECT r.id FROM reports r
                        WHERE r.paper_id = p.id AND r.status = 'report_ready' AND r.deleted_at IS NULL
                          AND r.pipeline_version = $5
                        LIMIT 1) AS report_id,
                       (SELECT j.job_id FROM job_queue j
                        WHERE j.tenant_id = $1 AND j.user_id = $2
                          AND j.job_type = 'report_generation_v2'
                          AND j.business_key = CONCAT('report:', $5, ':', p.id)
                          AND j.status IN ('queued', 'running', 'retryable')
                        ORDER BY j.created_at DESC LIMIT 1) AS job_id
                FROM papers p
                WHERE p.tenant_id = $1 AND p.user_id = $2 AND p.arxiv_id = $3 AND p.source_revision = $4
                LIMIT 1
            """, tenant, user, identifier, revision, pipeline_version)
            return dict(row) if row else None

class ManualArxivService:
    def __init__(self, repository: AsyncpgManualArxivRepository, adapter: ArxivLiveMetadataAdapter) -> None:
        self._repository, self._adapter = repository, adapter

    async def preview(self, *, tenant_id: str, user_id: str, arxiv_input: str, pipeline_version: str | None = None) -> ManualArxivPreviewResponse:
        ref = parse_arxiv_reference(arxiv_input)
        metadata = await self._adapter.resolve(ref)
        has_html = True
        source_mode = "native_arxiv_html"
        if hasattr(self._adapter, "check_html_availability"):
            has_html, source_mode = await self._adapter.check_html_availability(metadata.identifier, metadata.revision)

        existing = await self._repository.find_existing(
            tenant_id=tenant_id,
            user_id=user_id,
            identifier=metadata.identifier,
            revision=metadata.revision,
            pipeline_version=pipeline_version,
        )
        existing_status = "none"
        report_id = None
        paper_id = None
        job_id = None
        message = None

        if existing:
            paper_id = existing.get("paper_id")
            report_id = existing.get("report_id")
            job_id = existing.get("job_id")
            p_status = existing.get("paper_status")
            if report_id:
                existing_status = "ready"
                message = "Laporan untuk paper ini sudah selesai dibuat dan siap dibaca."
            elif job_id or p_status == "processing":
                existing_status = "processing"
                message = "Paper ini sedang dalam proses pengerjaan oleh worker."
            elif p_status == "deferred":
                existing_status = "deferred"
                message = "Paper ini sudah tersimpan dalam daftar tertunda Anda."

        if not has_html and existing_status == "none":
            message = "Paper ini tidak memiliki format teks HTML lengkap (arXiv HTML maupun ar5iv). Laporan analisis hanya dapat dibuat dari paper berformat HTML."

        return ManualArxivPreviewResponse(
            identifier=metadata.identifier,
            revision=metadata.revision,
            title=metadata.title,
            authors=metadata.authors,
            abstract_en=metadata.abstract_en,
            published_at=metadata.published_at,
            withdrawn=metadata.withdrawn,
            has_html_source=has_html,
            source_mode=source_mode,
            existing_status=existing_status,
            report_id=report_id,
            paper_id=paper_id,
            job_id=job_id,
            message=message,
        )

    async def submit(self, *, tenant_id:str,user_id:str,arxiv_input:str,idempotency_key:str,withdrawn_confirmation:bool,pipeline_version: str | None = None,correlation_id:UUID)->ManualArxivResult:
        ref = parse_arxiv_reference(arxiv_input)
        metadata = await self._adapter.resolve(ref)
        if hasattr(self._adapter, "check_html_availability"):
            has_html, _ = await self._adapter.check_html_availability(metadata.identifier, metadata.revision)
            if not has_html:
                raise ManualArxivError("Paper tidak dapat diproses karena tidak memiliki format teks HTML (arXiv HTML maupun ar5iv).")
        if metadata.withdrawn and not withdrawn_confirmation:
            raise WithdrawnConfirmationRequired("withdrawn paper requires explicit confirmation")
        if metadata.withdrawn:
            metadata=ArxivMetadata(**{**metadata.__dict__,"withdrawn":False})
        return await self._repository.submit(tenant_id=tenant_id,user_id=user_id,metadata=metadata,idempotency_key=idempotency_key,pipeline_version=pipeline_version,correlation_id=correlation_id)
