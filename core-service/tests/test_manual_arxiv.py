from datetime import datetime, timezone
from uuid import UUID, uuid4
import os
import asyncpg
import pytest
from core_service.infrastructure.manual_arxiv_runtime import ArxivMetadata, AsyncpgManualArxivRepository, ManualArxivService, WithdrawnConfirmationRequired, parse_arxiv_reference

NOW=datetime(2026,8,31,tzinfo=timezone.utc)
class _Adapter:
    def __init__(self, withdrawn=False): self.withdrawn=withdrawn
    async def resolve(self, reference): return ArxivMetadata(reference.identifier,reference.revision or "v3","Title","English abstract",["Author"],NOW,self.withdrawn)
def job_args(): return str(uuid4()),str(uuid4())
async def clean(pool): await pool.execute("""DO $$ DECLARE r record; BEGIN FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version') LOOP EXECUTE 'TRUNCATE TABLE public.'||quote_ident(r.tablename)||' CASCADE'; END LOOP; END $$""")
@pytest.mark.asyncio
async def test_manual_id_url_revision_duplicate_quota_and_withdrawn():
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'])
    try:
        await clean(pool); tenant,user=job_args(); service=ManualArxivService(AsyncpgManualArxivRepository(pool,1),_Adapter())
        first=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2401.12345',idempotency_key='a'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        duplicate=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='https://arxiv.org/abs/2401.12345v3',idempotency_key='b'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        assert first.job_id == duplicate.job_id and first.resolved_revision == 'v3'
        assert await pool.fetchval("SELECT count(*) FROM job_queue WHERE job_type='report_generation_v2'")==1
        assert await pool.fetchval("SELECT count(*) FROM triage_decisions WHERE score_source='manual_arxiv_implicit_accept'") == 1
        assert await pool.fetchval("SELECT count(*) FROM audit_log WHERE event_type='manual_arxiv_submitted'") == 1
        assert parse_arxiv_reference('2401.12345v2').revision=='v2'
        report_id = uuid4()
        await pool.execute("INSERT INTO reports(id,tenant_id,user_id,paper_id,pipeline_version,status,generated_at) VALUES($1,$2,$3,$4,'html_single_paper_v2','report_ready',now())", report_id, UUID(tenant), UUID(user), first.paper_id)
        redirect = await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2401.12345v3',idempotency_key='c'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        assert redirect.outcome == 'redirect' and redirect.report_id == report_id
        await pool.execute("UPDATE job_queue SET status='failed'")
        second=await service.submit(tenant_id=tenant,user_id=user,arxiv_input='2501.12345',idempotency_key='d'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        assert second.outcome=='deferred' and second.status=='deferred'
        withdrawn = ManualArxivService(AsyncpgManualArxivRepository(pool,2),_Adapter(True))
        with pytest.raises(WithdrawnConfirmationRequired): await withdrawn.submit(tenant_id=tenant,user_id=user,arxiv_input='2601.12345',idempotency_key='e'*16,withdrawn_confirmation=False,correlation_id=uuid4())
        confirmed = await withdrawn.submit(tenant_id=tenant,user_id=user,arxiv_input='2601.12345',idempotency_key='f'*16,withdrawn_confirmation=True,correlation_id=uuid4())
        assert confirmed.outcome == 'queued'
    finally: await pool.close()


@pytest.mark.asyncio
async def test_manual_submit_honors_requested_pipeline_version():
    pool=await asyncpg.create_pool(os.environ['DATABASE_URL'])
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
