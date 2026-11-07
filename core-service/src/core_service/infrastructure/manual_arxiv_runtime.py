"""Perintah manual arXiv produksi: metadata langsung dan satu transaksi durable."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel

from contracts.api.v1.manual_arxiv import (
    ManualArxivPreviewResponse,
    ManualArxivVersionOption,
)
from contracts.digests import sha256_text
from contracts.arxiv import (
    ArxivLiveMetadataAdapter,
    ArxivMetadata,
    ArxivNotFoundError,
    ArxivReference,
    ManualArxivError,
    WithdrawnConfirmationRequired,
    parse_arxiv_reference,
)
from core_service.domain.job_queue_enqueue import enqueue_job
from persistence.report_format_selection import resolve_report_format, enqueue_selected_report
from core_service.infrastructure import translator as translator_module
from core_service.infrastructure.manual_arxiv_versions import _live_version_history
from core_service.infrastructure.paper_decision_persistence import persist_proxy_decision


class ManualArxivExcludedError(ManualArxivError):
    """Kesalahan saat paper berada pada daftar pengecualian permanen pengguna."""


class ManualArxivResult(BaseModel):
    """Hasil ringkas pengajuan manual, termasuk outcome dan status publiknya."""

    outcome: str
    paper_id: UUID | None = None
    job_id: UUID | None = None
    report_id: UUID | None = None
    resolved_revision: str
    status: str


@dataclass(frozen=True)
class _PresentationTranslation:
    """Terjemahan presentasi hasil inline beserta status degradasinya."""

    abstract_id: str | None
    status: str


from .manual_arxiv_projection import (
    _normalize_public_status, _expected_abstract_hash, _cached_translation_valid,
    _existing_state, _EXISTING_SELECT,
)


class AsyncpgManualArxivRepository:
    """Repositori transaksional input manual arXiv dengan ledger kuota bersama."""

    def __init__(self, pool: Any, daily_limit: int) -> None:
        """Mengikat pool, daily_limit untuk operasi AsyncpgManualArxivRepository."""
        if not 1 <= daily_limit <= 100:
            raise ValueError("MANUAL_REPORT_DAILY_QUOTA must be 1..100")
        self._pool, self._daily_limit = pool, daily_limit

    async def submit(self, *, tenant_id: str, user_id: str, metadata: ArxivMetadata, idempotency_key: str, pipeline_version: str | None, correlation_id: UUID, format_id: UUID | None = None, format_revision: int | None = None) -> ManualArxivResult:
        """Mengajukan paper manual tanpa I/O jaringan di dalam transaksi berlock."""

        tenant, user = UUID(tenant_id), UUID(user_id)
        translator_version = translator_module.current_translator_version()
        precheck = await self.find_existing(tenant_id=tenant_id, user_id=user_id, identifier=metadata.identifier, revision=metadata.revision, pipeline_version=pipeline_version, format_id=format_id, format_revision=format_revision)
        if precheck and precheck.get("excluded"):
            raise ManualArxivExcludedError("Paper ini ada dalam daftar pengecualian permanen Anda.")
        translation = await self._prepare_translation(metadata.abstract_en, precheck, translator_version)

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1), hashtext($2))", str(tenant), str(user))
                from persistence.report_admission import lock_report_account
                await lock_report_account(conn, tenant, user)
                selection = await resolve_report_format(conn, tenant, user, pipeline_version, format_id=format_id, revision=format_revision)
                pipeline_version = selection.pipeline_version
                existing = await conn.fetchrow(_EXISTING_SELECT.format(lock="FOR UPDATE"), tenant, user, metadata.identifier, metadata.revision, pipeline_version, selection.format_id)
                if existing and existing["excluded"]:
                    raise ManualArxivExcludedError("Paper ini ada dalam daftar pengecualian permanen Anda.")
                if existing and existing["report_id"]:
                    return ManualArxivResult(outcome="redirect", paper_id=existing["paper_id"], report_id=existing["report_id"], resolved_revision=metadata.revision, status="report_ready")
                if existing:
                    replay = await conn.fetchrow(
                        "SELECT job_id,status FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type=$5 AND business_key=$3 AND idempotency_key=$4",
                        tenant, user, selection.business_key(existing["paper_id"]), idempotency_key, selection.job_type,
                    )
                    if replay is not None:
                        return ManualArxivResult(outcome="queued", paper_id=existing["paper_id"], job_id=replay["job_id"], resolved_revision=metadata.revision, status=_normalize_public_status(str(replay["status"])))
                    active = await conn.fetchrow("SELECT job_id,status FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type=$4 AND business_key=$3 AND status IN ('queued','running','retryable') ORDER BY created_at DESC LIMIT 1", tenant, user, selection.business_key(existing["paper_id"]), selection.job_type)
                    if active is not None:
                        return ManualArxivResult(outcome="queued", paper_id=existing["paper_id"], job_id=active["job_id"], resolved_revision=metadata.revision, status=_normalize_public_status(str(active["status"])))
                if metadata.withdrawn:
                    raise WithdrawnConfirmationRequired("withdrawn paper requires explicit confirmation")
                paper_id = existing["paper_id"] if existing else uuid4()
                if not existing and translation is None:
                    translation = _PresentationTranslation(abstract_id=None, status="translation_pending")
                if not existing:
                    abstract_id = translation.abstract_id if translation else None
                    translation_status = translation.status if translation else "translation_pending"
                    await conn.execute("""INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,abstract_id,translation_status,published_at,status,abstract_hash) VALUES($1,$2,$3,$4,$5,$6,$7::jsonb,$8,$9,$10,$11,'pending_triage',$12)""", paper_id, tenant, user, metadata.identifier, metadata.revision, metadata.title, json.dumps(metadata.authors), metadata.abstract_en, abstract_id, translation_status, metadata.published_at, _expected_abstract_hash(metadata.abstract_en))
                elif translation is not None and translation.abstract_id:
                    await conn.execute("UPDATE papers SET abstract_id=$1, translation_status=$2, updated_at=now(), version=version+1 WHERE id=$3 AND tenant_id=$4 AND user_id=$5", translation.abstract_id, translation.status, paper_id, tenant, user)
                if translation is not None and translation.abstract_id:
                    await self._record_translation_provenance(conn, tenant, user, paper_id, metadata.abstract_en, translator_version, correlation_id)
                if translation is not None and translation.abstract_id is None:
                    await self._ensure_translation_job(conn, tenant, user, paper_id, correlation_id, requeue=existing is not None)
                from persistence.report_admission import ReportQuotaExceeded, ensure_report_capacity
                try:
                    await ensure_report_capacity(conn, tenant, user, limit=self._daily_limit)
                    deferred = False
                except ReportQuotaExceeded:
                    deferred = True
                status, action = ("deferred", "defer") if deferred else ("processing", "accept")
                await conn.execute("UPDATE papers SET status=$1::paper_status,decision='selected',decision_actor='user',decided_at=now(),updated_at=now(),version=version+1 WHERE id=$2 AND tenant_id=$3 AND user_id=$4", status, paper_id, tenant, user)
                await persist_proxy_decision(
                    conn,
                    tenant_id=tenant,
                    user_id=user,
                    paper_id=paper_id,
                    action=action,
                    mutation_id=idempotency_key,
                    label_source="manual_arxiv",
                    proxy_idempotency_key=idempotency_key,
                    correlation_id=correlation_id,
                )
                await conn.execute("""INSERT INTO audit_log(id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id) VALUES($1,$2,$3,'manual_arxiv_submitted','paper',$4,$5,$6::jsonb,$7)""", uuid4(), tenant, user, str(paper_id), action, json.dumps({"arxiv_id": metadata.identifier, "revision": metadata.revision}), correlation_id)
                if deferred:
                    return ManualArxivResult(outcome="deferred", paper_id=paper_id, resolved_revision=metadata.revision, status="deferred")
                key = f"report:{pipeline_version}:{paper_id}"
                row = await enqueue_selected_report(
                    conn, selection=selection, paper_id=paper_id,
                    tenant_id=tenant,
                    user_id=user,
                    job_type="report_generation_v2",
                    business_key=key,
                    idempotency_key=idempotency_key,
                    correlation_id=correlation_id,
                    conflict="touch",
                    returning="job_id",
                )
                return ManualArxivResult(outcome="queued", paper_id=paper_id, job_id=row["job_id"], resolved_revision=metadata.revision, status="queued")

    async def _prepare_translation(self, abstract_en: str, precheck: Any, translator_version: str) -> _PresentationTranslation | None:
        """Menyiapkan terjemahan inline di luar transaksi, atau None bila cache valid."""

        if precheck is not None:
            if precheck.get("report_id") or precheck.get("job_id"):
                return None
            if precheck.get("abstract_id") and _cached_translation_valid(precheck, abstract_en, translator_version):
                return None
        translated = await translator_module.translate_abstracts([abstract_en], translator_version=translator_version)
        abstract_id = translated[0] if translated else None
        return _PresentationTranslation(abstract_id=abstract_id, status="azure_translate" if abstract_id else "translation_pending")

    async def _record_translation_provenance(self, conn: Any, tenant: UUID, user: UUID, paper_id: UUID, abstract_en: str, translator_version: str, correlation_id: UUID) -> None:
        """Mencatat provenance versi translator dan hash sumber untuk validasi cache."""

        metadata = {"translator_version": translator_version, "source_hash": _expected_abstract_hash(abstract_en), "target_language": "id"}
        await conn.execute("""INSERT INTO audit_log(id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id) VALUES($1,$2,$3,'translation_cached','paper',$4,'azure_translate',$5::jsonb,$6)""", uuid4(), tenant, user, str(paper_id), json.dumps(metadata), correlation_id)

    async def _ensure_translation_job(self, conn: Any, tenant: UUID, user: UUID, paper_id: UUID, correlation_id: UUID, *, requeue: bool) -> None:
        """Memastikan job translasi aktif untuk paper pending, termasuk enqueue ulang."""

        business_key = f"paper:{paper_id}"
        active = await conn.fetchval("SELECT 1 FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type='translation_batch' AND business_key=$3 AND status IN ('queued','running','retryable') LIMIT 1", tenant, user, business_key)
        if active:
            return
        idempotency_key = f"requeue:{uuid4()}" if requeue else "initial"
        await enqueue_job(
            conn,
            tenant_id=tenant,
            user_id=user,
            job_type="translation_batch",
            business_key=business_key,
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
            conflict="nothing",
        )

    async def find_existing(self, *, tenant_id: str, user_id: str, identifier: str, revision: str, pipeline_version: str | None = None, format_id: UUID | None = None, format_revision: int | None = None) -> dict[str, Any] | None:
        """Membaca keadaan paper yang sudah ada pada scope pengguna tanpa lock."""

        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            selection = await resolve_report_format(conn, tenant, user, pipeline_version, format_id=format_id, revision=format_revision)
            pipeline_version = selection.pipeline_version
            row = await conn.fetchrow(_EXISTING_SELECT.format(lock=""), tenant, user, identifier, revision, pipeline_version, selection.format_id)
            return dict(row) if row else None


class ManualArxivService:
    """Orkestrasi pratinjau dan pengajuan manual dengan terjemahan presentasi."""

    def __init__(self, repository: AsyncpgManualArxivRepository, adapter: ArxivLiveMetadataAdapter) -> None:
        """Mengikat repository, adapter untuk operasi ManualArxivService."""
        self._repository, self._adapter = repository, adapter

    async def preview(self, *, tenant_id: str, user_id: str, arxiv_input: str, pipeline_version: str | None = None, format_id: UUID | None = None, format_revision: int | None = None) -> ManualArxivPreviewResponse:
        """Menampilkan metadata, terjemahan, daftar versi, dan status duplikat."""

        ref = parse_arxiv_reference(arxiv_input)
        metadata = await self._adapter.resolve(ref)
        has_html = True
        source_mode = "native_arxiv_html"
        if hasattr(self._adapter, "check_html_availability"):
            has_html, source_mode = await self._adapter.check_html_availability(metadata.identifier, metadata.revision)

        existing = await self._repository.find_existing(tenant_id=tenant_id, user_id=user_id, identifier=metadata.identifier, revision=metadata.revision, pipeline_version=pipeline_version, format_id=format_id, format_revision=format_revision)
        existing_status, report_id, paper_id, job_id, message = _existing_state(existing)
        abstract_id, translation_status = await self._presentation_translation(metadata, existing)
        version_options = await self._version_options(metadata, ref)

        if not has_html and existing_status == "none":
            message = "Paper ini tidak memiliki format teks HTML lengkap (arXiv HTML maupun ar5iv). Laporan analisis hanya dapat dibuat dari paper berformat HTML."

        return ManualArxivPreviewResponse(
            identifier=metadata.identifier,
            revision=metadata.revision,
            title=metadata.title,
            authors=metadata.authors,
            abstract_en=metadata.abstract_en,
            abstract_id=abstract_id,
            translation_status=translation_status,
            version_options=version_options,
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

    async def _presentation_translation(self, metadata: ArxivMetadata, existing: Any) -> tuple[str | None, str]:
        """Mengambil terjemahan dari cache valid atau menerjemahkan di luar transaksi."""

        translator_version = translator_module.current_translator_version()
        cached = existing.get("abstract_id") if existing else None
        if cached and _cached_translation_valid(existing, metadata.abstract_en, translator_version):
            return cached, (existing.get("translation_status") or "azure_translate")
        translated = await translator_module.translate_abstracts([metadata.abstract_en], translator_version=translator_version)
        abstract_id = translated[0] if translated else None
        return abstract_id, ("azure_translate" if abstract_id else "translation_pending")

    async def _version_options(self, metadata: ArxivMetadata, reference: ArxivReference) -> list[ManualArxivVersionOption]:
        """Menyusun opsi versi yang dapat dipilih pengguna pada pratinjau."""

        revisions: list[str] = []
        lister = getattr(self._adapter, "list_versions", None)
        if callable(lister):
            try:
                revisions = [str(revision) for revision in await lister(reference.identifier)]
            except Exception:
                revisions = []
        if not revisions and isinstance(self._adapter, ArxivLiveMetadataAdapter):
            revisions = list(await _live_version_history(metadata.identifier))
        if metadata.revision not in revisions:
            revisions.insert(0, metadata.revision)
        if reference.revision and reference.revision not in revisions:
            revisions.append(reference.revision)
        return [ManualArxivVersionOption(revision=revision, is_resolved=revision == metadata.revision) for revision in revisions]

    async def submit(self, *, tenant_id: str, user_id: str, arxiv_input: str, idempotency_key: str, withdrawn_confirmation: bool, pipeline_version: str | None = None, correlation_id: UUID, format_id: UUID | None = None, format_revision: int | None = None) -> ManualArxivResult:
        """Mengajukan paper manual setelah validasi HTML, withdrawn, dan exclusion."""

        ref = parse_arxiv_reference(arxiv_input)
        metadata = await self._adapter.resolve(ref)
        if hasattr(self._adapter, "check_html_availability"):
            has_html, _ = await self._adapter.check_html_availability(metadata.identifier, metadata.revision)
            if not has_html:
                raise ManualArxivError("Paper tidak dapat diproses karena tidak memiliki format teks HTML (arXiv HTML maupun ar5iv).")
        if metadata.withdrawn and not withdrawn_confirmation:
            raise WithdrawnConfirmationRequired("withdrawn paper requires explicit confirmation")
        if metadata.withdrawn:
            metadata = ArxivMetadata(**{**metadata.__dict__, "withdrawn": False})
        return await self._repository.submit(tenant_id=tenant_id, user_id=user_id, metadata=metadata, idempotency_key=idempotency_key, pipeline_version=pipeline_version, correlation_id=correlation_id, format_id=format_id, format_revision=format_revision)
