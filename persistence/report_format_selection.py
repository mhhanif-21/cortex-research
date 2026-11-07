"""Resolver format bersama dan penulisan antrean laporan builtin maupun custom secara atomik."""

import json
from dataclasses import dataclass
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL
from contracts.report_formats import SUPPORTED_PIPELINE_VERSIONS, SOURCE_READTHROUGH
from contracts.arxiv import parse_arxiv_reference
from persistence.format_studio import StudioConflictError, StudioNotFoundError, digest, decode
from persistence.job_queue_enqueue import enqueue_job
from persistence.report_admission import lock_report_account


@dataclass(frozen=True)
class ResolvedReportFormat:
    """Memisahkan identitas format dari mesin dan revisi immutable."""

    pipeline_version: str
    format_id: UUID | None = None
    revision: int | None = None
    specification: dict | None = None
    specification_hash: str | None = None

    @property
    def job_type(self) -> str:
        """Memilih handler existing yang sesuai dengan format terselesaikan."""
        return 'custom_format_report' if self.format_id else 'report_generation_v2'

    def business_key(self, paper_id) -> str:
        """Membedakan dua format custom yang memakai mesin sama."""
        return f'custom:{self.format_id}:{paper_id}' if self.format_id else f'report:{self.pipeline_version}:{paper_id}'


async def resolve_report_format(conn, tenant_id: UUID, user_id: UUID, requested: str | None = None,
                                *, format_id: UUID | None = None, revision: int | None = None) -> ResolvedReportFormat:
    """Mengunci revisi default terkini atau memvalidasi referensi eksplisit."""
    if format_id is not None and requested is not None:
        raise StudioConflictError('Choose either a builtin or a custom format')
    if format_id is None and requested is None:
        value = await conn.fetchval('SELECT generation_config FROM user_settings WHERE tenant_id=$1 AND user_id=$2', tenant_id, user_id)
        config = decode(value) or {}
        selected = config.get('default_format') or {}
        if selected.get('kind') == 'custom':
            format_id = UUID(selected['format_id'])
        else:
            requested = config.get('default_pipeline_version') or SOURCE_READTHROUGH
    if format_id is None:
        if requested not in SUPPORTED_PIPELINE_VERSIONS:
            raise StudioConflictError('Unsupported report format')
        return ResolvedReportFormat(requested)
    row = await conn.fetchrow('''SELECT f.latest_revision,r.specification,r.specification_hash,r.revision
        FROM report_formats f JOIN report_format_revisions r ON r.format_id=f.id
        AND r.revision=COALESCE($4,f.latest_revision)
        WHERE f.id=$1 AND f.tenant_id=$2 AND f.user_id=$3 AND f.archived_at IS NULL FOR SHARE OF f''',
        format_id, tenant_id, user_id, revision)
    if row is None:
        raise StudioNotFoundError('The selected format is unavailable')
    return ResolvedReportFormat('custom_format_v1', format_id, row['revision'],
                                decode(row['specification']), row['specification_hash'])


async def enqueue_selected_report(conn, *, selection: ResolvedReportFormat, paper_id: UUID,
                                  tenant_id: UUID, user_id: UUID, correlation_id: UUID, **options):
    """Menjaga admission, idempotensi dan snapshot dalam transaksi pemanggil."""
    options['job_type'] = selection.job_type
    options['business_key'] = selection.business_key(paper_id)
    if selection.format_id is None:
        return await enqueue_job(conn, tenant_id=tenant_id, user_id=user_id, correlation_id=correlation_id, **options)
    await lock_report_account(conn, tenant_id, user_id)
    idempotency = options.get('idempotency_key', 'v1')
    existing = await conn.fetchrow('''SELECT job_id,status FROM job_queue
        WHERE tenant_id=$1 AND user_id=$2 AND job_type='custom_format_report' AND business_key=$3
        AND (idempotency_key=$4 OR status IN ('queued','running','retryable'))
        ORDER BY (idempotency_key=$4) DESC,created_at DESC LIMIT 1''',
        tenant_id, user_id, options['business_key'], idempotency)
    if existing:
        return existing if options.get('returning', 'none') != 'none' else None
    committed = await conn.fetchval('''SELECT 1 FROM reports WHERE tenant_id=$1 AND user_id=$2
        AND paper_id=$3 AND format_id=$4 AND deleted_at IS NULL''', tenant_id, user_id, paper_id, selection.format_id)
    if committed:
        raise StudioConflictError('This paper already has a report in that format')
    paper = await conn.fetchrow('SELECT arxiv_id,source_revision FROM papers WHERE id=$1 AND tenant_id=$2 AND user_id=$3',
                               paper_id, tenant_id, user_id)
    if paper is None:
        raise StudioNotFoundError('Paper not found')
    reference = parse_arxiv_reference(paper['arxiv_id'])
    revision = reference.revision or str(paper['source_revision'])
    revision = revision if revision.startswith('v') else 'v' + revision
    source_reference = reference.identifier + revision
    parse_arxiv_reference(source_reference)
    request_id = uuid5(NAMESPACE_URL, f'custom-report:{tenant_id}:{user_id}:{idempotency}:{selection.format_id}:{paper_id}')
    original = {'request_id': str(request_id), 'paper_id': str(paper_id),
                'format_id': str(selection.format_id), 'revision': selection.revision}
    payload = dict(original, specification=selection.specification,
                   specification_hash=selection.specification_hash, source_reference=source_reference)
    identifier = options.setdefault('job_id', uuid4())
    await conn.execute('''INSERT INTO format_studio_commands(id,tenant_id,user_id,room_id,kind,
        idempotency_key,request_hash,payload) VALUES($1,$2,$3,NULL,'report',$4,$5,$6::jsonb)''',
        identifier, tenant_id, user_id, request_id, digest({'kind': 'report', 'payload': original}), json.dumps(payload))
    options['payload_ref'] = str(identifier)
    return await enqueue_job(conn, tenant_id=tenant_id, user_id=user_id, correlation_id=correlation_id, **options)
