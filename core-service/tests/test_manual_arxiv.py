from datetime import datetime, timezone
from uuid import UUID, uuid4
import json
import os
import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest
from core_service.infrastructure import manual_arxiv_runtime
from core_service.infrastructure.manual_arxiv_runtime import ArxivMetadata, AsyncpgManualArxivRepository, ManualArxivExcludedError, ManualArxivService, WithdrawnConfirmationRequired, parse_arxiv_reference
from contracts.arxiv import ArxivNotFoundError, ManualArxivError

NOW=datetime(2026,8,31,tzinfo=timezone.utc)
class _Adapter:
    def __init__(self, withdrawn=False): self.withdrawn=withdrawn
    async def resolve(self, reference): return ArxivMetadata(reference.identifier,reference.revision or "v3","Title","English abstract",["Author"],NOW,self.withdrawn)
def job_args(): return str(uuid4()),str(uuid4())
async def clean(pool): await pool.execute("""DO $$ DECLARE r record; BEGIN FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname='cortex' AND tablename <> 'alembic_version') LOOP EXECUTE 'TRUNCATE TABLE cortex.'||quote_ident(r.tablename)||' CASCADE'; END LOOP; END $$""")
@pytest.mark.asyncio
async def test_manual_id_url_revision_duplicate_quota_and_withdrawn():
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        await clean(pool); tenant,user=job_args(); service=ManualArxivService(AsyncpgManualArxivRepository(pool,1),_Adapter())
        first=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2401.12345',idempotency_key='a'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        first_decision = await pool.fetchrow("SELECT decision,decision_actor,decided_at FROM papers WHERE id=$1", first.paper_id)
        assert (first_decision["decision"], first_decision["decision_actor"]) == ("selected", "user")
        assert first_decision["decided_at"] is not None
        duplicate=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='https://arxiv.org/abs/2401.12345v3',idempotency_key='b'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        assert first.job_id == duplicate.job_id and first.resolved_revision == 'v3'
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'")==1
        assert await pool.fetchval("SELECT count(*) FROM triage_decisions WHERE score_source='llm_proxy' AND interest_score IS NULL") == 1
        assert await pool.fetchval("SELECT count(*) FROM training_examples WHERE label_source='manual_arxiv' AND interest_score IS NULL") == 1
        proxy = await pool.fetchrow("SELECT payload_ref, idempotency_key FROM job_queue WHERE job_type='triage.proxy_interest_score'")
        assert json.loads(proxy["payload_ref"])["score_range"] == [7, 10]
        assert proxy["idempotency_key"] == 'a'*16
        assert await pool.fetchval("SELECT count(*) FROM audit_log WHERE event_type='manual_arxiv_submitted'") == 1
        assert parse_arxiv_reference('2401.12345v2').revision=='v2'
        report_id = uuid4()
        await pool.execute("INSERT INTO reports(id,tenant_id,user_id,paper_id,pipeline_version,status,generated_at) VALUES($1,$2,$3,$4,'html_single_paper_v2','report_ready',now())", report_id, UUID(tenant), UUID(user), first.paper_id)
        redirect = await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2401.12345v3',idempotency_key='c'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        assert redirect.outcome == 'redirect' and redirect.report_id == report_id
        await pool.execute("UPDATE job_queue SET status='failed'")
        second=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2501.12345',idempotency_key='d'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        assert second.outcome=='deferred' and second.status=='deferred'
        deferred_decision = await pool.fetchrow("SELECT decision,decision_actor FROM papers WHERE id=$1", second.paper_id)
        assert (deferred_decision["decision"], deferred_decision["decision_actor"]) == ("selected", "user")
        assert await pool.fetchval("SELECT count(*) FROM triage_decisions WHERE action='defer' AND score_source='llm_proxy'") == 1
        assert await pool.fetchval("SELECT count(*) FROM training_examples WHERE label_source='manual_arxiv'") == 2
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='triage.proxy_interest_score'") == 2
        withdrawn = ManualArxivService(AsyncpgManualArxivRepository(pool,2),_Adapter(True))
        with pytest.raises(WithdrawnConfirmationRequired): await withdrawn.submit(tenant_id=tenant,user_id=user,arxiv_input='2601.12345',idempotency_key='e'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        confirmed = await withdrawn.submit(tenant_id=tenant,user_id=user,arxiv_input='2601.12345',idempotency_key='f'*16,withdrawn_confirmation=True,correlation_id=uuid4())
        assert confirmed.outcome == 'queued'
        assert await pool.fetchval("SELECT count(*) FROM triage_decisions WHERE score_source='llm_proxy'") == 3
        assert await pool.fetchval("SELECT count(*) FROM training_examples WHERE label_source='manual_arxiv'") == 3
    finally: await pool.close()


@pytest.mark.asyncio
async def test_manual_submit_honors_requested_pipeline_version():
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        await clean(pool); tenant,user=job_args(); service=ManualArxivService(AsyncpgManualArxivRepository(pool,5),_Adapter())
        result=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2701.11111',idempotency_key='g'*16,withdrawn_confirmation=False,pipeline_version='number_facts_v1',correlation_id=uuid4())
        key=await pool.fetchval("SELECT business_key FROM job_queue WHERE job_id=$1", result.job_id)
        assert key == f"report:number_facts_v1:{result.paper_id}"

        # Format berbeda untuk paper yang sama diizinkan sebagai job terpisah.
        other=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2701.11111',idempotency_key='h'*16,withdrawn_confirmation=False,pipeline_version='critical_review_v1',correlation_id=uuid4())
        assert other.job_id != result.job_id
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'")==2
    finally: await pool.close()


class _VersionedAdapter(_Adapter):
    async def list_versions(self, identifier): return ["v3","v2","v1"]


@pytest.mark.asyncio
async def test_preview_includes_translation_and_version_options(monkeypatch):
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        await clean(pool); tenant,user=job_args()
        async def fake_translate(texts, **kwargs): return [f"[id] {text}" for text in texts]
        monkeypatch.setattr(manual_arxiv_runtime.translator_module, "translate_abstracts", fake_translate)
        service=ManualArxivService(AsyncpgManualArxivRepository(pool,1),_VersionedAdapter())
        preview=await service.preview(tenant_id=tenant,user_id=user,arxiv_input='2401.12345')
        assert preview.abstract_id == "[id] English abstract"
        assert preview.translation_status == "azure_translate"
        assert [option.revision for option in preview.version_options] == ["v3","v2","v1"]
        assert [option.is_resolved for option in preview.version_options] == [True,False,False]
    finally: await pool.close()


@pytest.mark.asyncio
async def test_preview_rejects_invalid_identifier_and_not_found():
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        await clean(pool); tenant,user=job_args(); service=ManualArxivService(AsyncpgManualArxivRepository(pool,1),_Adapter())
        with pytest.raises(ManualArxivError): await service.preview(tenant_id=tenant,user_id=user,arxiv_input='not-an-id')

        class _Missing(_Adapter):
            async def resolve(self, reference): raise ArxivNotFoundError("Arxiv paper not found")
        missing=ManualArxivService(AsyncpgManualArxivRepository(pool,1),_Missing())
        with pytest.raises(ArxivNotFoundError): await missing.preview(tenant_id=tenant,user_id=user,arxiv_input='2401.12345')
    finally: await pool.close()


class _TrackingTransaction:
    def __init__(self, tracker, conn): self._tracker,self._transaction=tracker,conn.transaction()
    async def __aenter__(self):
        await self._transaction.__aenter__()
        self._tracker.in_transaction=True
        return self
    async def __aexit__(self, *args):
        self._tracker.in_transaction=False
        return await self._transaction.__aexit__(*args)


class _TrackingConn:
    def __init__(self, conn, tracker): self._conn,self._tracker=conn,tracker
    def __getattr__(self, name): return getattr(self._conn, name)
    def transaction(self): return _TrackingTransaction(self._tracker, self._conn)


class _TrackingAcquire:
    def __init__(self, pool, tracker): self._pool,self._tracker=pool,tracker
    async def __aenter__(self):
        self._conn=await self._pool.acquire()
        return _TrackingConn(self._conn, self._tracker)
    async def __aexit__(self, *args): await self._pool.release(self._conn)


class _TrackingPool:
    def __init__(self, pool): self._pool,self.in_transaction=pool,False
    def acquire(self): return _TrackingAcquire(self._pool, self)


@pytest.mark.asyncio
async def test_submit_translates_outside_locked_transaction(monkeypatch):
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        await clean(pool); tenant,user=job_args(); tracker=_TrackingPool(pool); calls=[]
        async def fake_translate(texts, **kwargs):
            calls.append(tracker.in_transaction)
            return [f"[id] {text}" for text in texts]
        monkeypatch.setattr(manual_arxiv_runtime.translator_module, "translate_abstracts", fake_translate)
        repository=AsyncpgManualArxivRepository(tracker,1)
        service=ManualArxivService(repository,_Adapter())
        result=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2801.11111',idempotency_key='i'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        assert result.outcome == 'queued'
        assert calls and all(in_transaction is False for in_transaction in calls)
        assert await pool.fetchval("SELECT abstract_id FROM papers WHERE id=$1", result.paper_id) == "[id] English abstract"
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='translation_batch'") == 0
    finally: await pool.close()


@pytest.mark.asyncio
async def test_submit_reenqueues_translation_for_pending_legacy_paper():
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        await clean(pool); tenant,user=job_args(); tenant_uuid,user_uuid=UUID(tenant),UUID(user)
        paper_id=uuid4()
        await pool.execute("""INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,abstract_hash,status) VALUES($1,$2,$3,'2901.22222','v3','Legacy','["Author"]'::jsonb,'Legacy abstract','sha256:legacy','deferred')""", paper_id, tenant_uuid, user_uuid)
        service=ManualArxivService(AsyncpgManualArxivRepository(pool,5),_Adapter())
        result=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2901.22222v3',idempotency_key='j'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        assert result.paper_id == paper_id
        job=await pool.fetchrow("SELECT idempotency_key FROM job_queue WHERE job_type='translation_batch' AND business_key=$1", f"paper:{paper_id}")
        assert job is not None and job["idempotency_key"].startswith("requeue:")
    finally: await pool.close()


@pytest.mark.asyncio
async def test_exclusion_blocks_preview_and_submit():
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        await clean(pool); tenant,user=job_args(); tenant_uuid,user_uuid=UUID(tenant),UUID(user)
        service=ManualArxivService(AsyncpgManualArxivRepository(pool,5),_Adapter())
        first=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='3001.33333',idempotency_key='k'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        await pool.execute("INSERT INTO exclusions(id,tenant_id,user_id,paper_id,reason) VALUES($1,$2,$3,$4,'user_rejected')", uuid4(), tenant_uuid, user_uuid, first.paper_id)
        preview=await service.preview(tenant_id=tenant,user_id=user,arxiv_input='3001.33333')
        assert preview.existing_status == "excluded"
        with pytest.raises(ManualArxivExcludedError):
            await service.submit(tenant_id=tenant,user_id=user,arxiv_input='3001.33333',idempotency_key='l'*16,withdrawn_confirmation=False,correlation_id=uuid4())
    finally: await pool.close()


@pytest.mark.asyncio
async def test_manual_quota_counts_report_admissions():
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        await clean(pool); tenant,user=job_args(); tenant_uuid,user_uuid=UUID(tenant),UUID(user)
        from test_support.report_admission import seed_report_usage
        async with pool.acquire() as conn:
            await seed_report_usage(conn, tenant_uuid, user_uuid, 1)
        service=ManualArxivService(AsyncpgManualArxivRepository(pool,1),_Adapter())
        result=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='3101.44444',idempotency_key='m'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        assert result.outcome == 'deferred' and result.job_id is None
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2' AND status='queued'") == 0
    finally: await pool.close()
