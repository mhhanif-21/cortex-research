"""Production manual-Arxiv command: live metadata plus one durable transaction."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

_ID = re.compile(r"^(\d{4}\.\d{4,5})(?:v(\d+))?$")
_URL = re.compile(r"^https://arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v(\d+))?(?:\.pdf)?$")
_ATOM = "{http://www.w3.org/2005/Atom}"


class ManualArxivError(ValueError): pass
class ArxivNotFoundError(ManualArxivError): pass
class WithdrawnConfirmationRequired(ManualArxivError): pass

@dataclass(frozen=True)
class ArxivReference:
    identifier: str
    revision: str | None

@dataclass(frozen=True)
class ArxivMetadata:
    identifier: str; revision: str; title: str; abstract_en: str; authors: list[str]; published_at: datetime; withdrawn: bool

class ManualArxivResult(BaseModel):
    outcome: str
    paper_id: UUID | None = None
    job_id: UUID | None = None
    report_id: UUID | None = None
    resolved_revision: str
    status: str

_ID_EXTRACT = re.compile(r"(\d{4}\.\d{4,5})(?:v(\d+))?")

def parse_arxiv_reference(value: str) -> ArxivReference:
    normalized = value.strip()
    if "?" in normalized:
        normalized = normalized.split("?", 1)[0]
    if "#" in normalized:
        normalized = normalized.split("#", 1)[0]
    normalized = normalized.rstrip("/")
    match = _ID_EXTRACT.search(normalized)
    if not match:
        raise ManualArxivError("arxiv_input must be an Arxiv ID or https://arxiv.org URL")
    return ArxivReference(match.group(1), f"v{match.group(2)}" if match.group(2) else None)

def _normalize_public_status(status: str) -> str:
    if status == "running":
        return "running"
    if status == "succeeded":
        return "succeeded"
    if status in {"failed", "cancelled"}:
        return "failed"
    return "queued"

class ArxivLiveMetadataAdapter:
    """Official HTTPS Atom lookup; no synthetic metadata is available at runtime."""
    async def resolve(self, reference: ArxivReference) -> ArxivMetadata:
        query = urllib.parse.urlencode({"id_list": reference.identifier + (reference.revision or "")})
        url = f"https://export.arxiv.org/api/query?{query}"
        try:
            payload = await asyncio.to_thread(self._fetch, url)
        except (OSError, TimeoutError) as exc:
            raise ManualArxivError("Arxiv metadata is temporarily unavailable") from exc
        try:
            root = ET.fromstring(payload)
        except ET.ParseError as exc:
            raise ManualArxivError("Arxiv returned invalid metadata") from exc
        entry = root.find(f"{_ATOM}entry")
        if entry is None:
            raise ArxivNotFoundError("Arxiv paper not found")
        identifier = (entry.findtext(f"{_ATOM}id") or "").rstrip("/").rsplit("/", 1)[-1]
        parsed = _ID.fullmatch(identifier)
        if parsed is None:
            raise ManualArxivError("Arxiv returned an invalid identifier")
        revision = f"v{parsed.group(2) or '1'}"
        if reference.revision and revision != reference.revision:
            raise ArxivNotFoundError("requested Arxiv revision was not found")
        title = " ".join((entry.findtext(f"{_ATOM}title") or "").split())
        abstract = " ".join((entry.findtext(f"{_ATOM}summary") or "").split())
        try:
            published = datetime.fromisoformat(
                (entry.findtext(f"{_ATOM}published") or "").replace("Z", "+00:00")
            )
        except ValueError as exc:
            raise ManualArxivError("Arxiv metadata has an invalid publication time") from exc
        if not title or not abstract:
            raise ManualArxivError("Arxiv metadata is incomplete")
        authors = [" ".join((a.findtext(f"{_ATOM}name") or "").split()) for a in entry.findall(f"{_ATOM}author")]
        withdrawn = "withdrawn" in abstract.casefold() or "withdrawn" in title.casefold()
        return ArxivMetadata(parsed.group(1), revision, title, abstract, [a for a in authors if a], published, withdrawn)
    @staticmethod
    def _fetch(url: str) -> bytes:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.read(1_000_000)

class AsyncpgManualArxivRepository:
    def __init__(self, pool: Any, daily_limit: int) -> None:
        if not 1 <= daily_limit <= 100:
            raise ValueError("MANUAL_REPORT_DAILY_QUOTA must be 1..100")
        self._pool, self._daily_limit = pool, daily_limit
    async def submit(self, *, tenant_id: str, user_id: str, metadata: ArxivMetadata, idempotency_key: str, correlation_id: UUID) -> ManualArxivResult:
        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1), hashtext($2))",
                    str(tenant),
                    str(user),
                )
                existing = await conn.fetchrow("""
                    SELECT p.id,
                           (SELECT r.id FROM reports r
                            WHERE r.paper_id=p.id AND r.status='report_ready' AND r.deleted_at IS NULL
                            LIMIT 1) AS report_id
                    FROM papers p
                    WHERE p.tenant_id=$1 AND p.user_id=$2 AND p.arxiv_id=$3 AND p.source_revision=$4
                    FOR UPDATE
                """, tenant,user,metadata.identifier,metadata.revision)
                if existing and existing["report_id"]:
                    return ManualArxivResult(outcome="redirect", paper_id=existing["id"], report_id=existing["report_id"], resolved_revision=metadata.revision, status="report_ready")
                if existing:
                    active = await conn.fetchrow("SELECT job_id,status FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type='report_generation_v2' AND business_key=$3 AND status IN ('queued','running','retryable') ORDER BY created_at DESC LIMIT 1 FOR UPDATE", tenant,user,f"report:html_single_paper_v2:{existing['id']}")
                    if active is not None:
                        return ManualArxivResult(outcome="queued",paper_id=existing["id"],job_id=active["job_id"],resolved_revision=metadata.revision,status=_normalize_public_status(str(active["status"])))
                if metadata.withdrawn:
                    raise WithdrawnConfirmationRequired("withdrawn paper requires explicit confirmation")
                paper_id = existing["id"] if existing else uuid4()
                if not existing:
                    await conn.execute("""INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,translation_status,published_at,status,abstract_hash) VALUES($1,$2,$3,$4,$5,$6,$7::jsonb,$8,'translation_pending',$9,'pending_triage',$10)""", paper_id,tenant,user,metadata.identifier,metadata.revision,metadata.title,json.dumps(metadata.authors),metadata.abstract_en,metadata.published_at,"sha256:"+hashlib.sha256(metadata.abstract_en.encode()).hexdigest())
                used = await conn.fetchval("SELECT COALESCE(sum(units),0) FROM quota_usage_log WHERE tenant_id=$1 AND user_id=$2 AND capability='manual-report-generation' AND period_start=CURRENT_DATE",tenant,user)
                deferred = int(used or 0) >= self._daily_limit
                status, action, source = ("deferred","defer","manual_arxiv_quota_deferred") if deferred else ("processing","accept","manual_arxiv_implicit_accept")
                await conn.execute("UPDATE papers SET status=$1::paper_status,updated_at=now(),version=version+1 WHERE id=$2 AND tenant_id=$3 AND user_id=$4",status,paper_id,tenant,user)
                await conn.execute("""INSERT INTO triage_decisions(id,tenant_id,user_id,paper_id,action,interest_score,score_source,client_mutation_id) VALUES($1,$2,$3,$4,$5,8,$6,$7) ON CONFLICT(user_id,client_mutation_id) DO NOTHING""",uuid4(),tenant,user,paper_id,action,source,idempotency_key)
                await conn.execute("""INSERT INTO audit_log(id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id) VALUES($1,$2,$3,'manual_arxiv_submitted','paper',$4,$5,$6::jsonb,$7)""",uuid4(),tenant,user,str(paper_id),action,json.dumps({"arxiv_id":metadata.identifier,"revision":metadata.revision}),correlation_id)
                if deferred:
                    return ManualArxivResult(outcome="deferred",paper_id=paper_id,resolved_revision=metadata.revision,status="deferred")
                job_id=uuid4(); key=f"report:html_single_paper_v2:{paper_id}"
                row=await conn.fetchrow("""INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status,correlation_id) VALUES($1,$2,$3,'report_generation_v2',$4,$5,'f134.v1','queued',$6) ON CONFLICT(user_id,job_type,business_key,idempotency_key) DO UPDATE SET updated_at=job_queue.updated_at RETURNING job_id""",job_id,tenant,user,key,idempotency_key,correlation_id)
                await conn.execute("INSERT INTO quota_usage_log(id,tenant_id,user_id,capability,provider,period_start,units,correlation_id) VALUES($1,$2,$3,'manual-report-generation','gemini',CURRENT_DATE,1,$4)",uuid4(),tenant,user,correlation_id)
                return ManualArxivResult(outcome="queued",paper_id=paper_id,job_id=row["job_id"],resolved_revision=metadata.revision,status="queued")

class ManualArxivService:
    def __init__(self, repository: AsyncpgManualArxivRepository, adapter: ArxivLiveMetadataAdapter) -> None: self._repository,self._adapter=repository,adapter
    async def submit(self, *, tenant_id:str,user_id:str,arxiv_input:str,idempotency_key:str,withdrawn_confirmation:bool,correlation_id:UUID)->ManualArxivResult:
        metadata=await self._adapter.resolve(parse_arxiv_reference(arxiv_input))
        if metadata.withdrawn and not withdrawn_confirmation: raise WithdrawnConfirmationRequired("withdrawn paper requires explicit confirmation")
        if metadata.withdrawn: metadata=ArxivMetadata(**{**metadata.__dict__,"withdrawn":False})
        return await self._repository.submit(tenant_id=tenant_id,user_id=user_id,metadata=metadata,idempotency_key=idempotency_key,correlation_id=correlation_id)
