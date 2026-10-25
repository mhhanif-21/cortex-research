"""Pengujian korelasi audit tersimpan dan redaksi pada boundary produksi."""

import json
from uuid import uuid4

import pytest

from contracts.api.v1.papers import TriageRequest
from core_service.infrastructure.triage_runtime import AsyncpgTriageRepository
from tests.test_triage_runtime_integration import pool, _paper


@pytest.mark.asyncio
async def test_triage_audit_persists_correlation_action_and_owner_scope(pool):
    """Membuktikan keputusan nyata mencatat korelasi dan hanya terbaca pemiliknya."""
    tenant, user, correlation = uuid4(), uuid4(), uuid4()
    paper = await _paper(pool, tenant, user)
    repository = AsyncpgTriageRepository(pool, str(uuid4()))
    await repository.apply(
        tenant_id=str(tenant), user_id=str(user), paper_id=str(paper),
        request=TriageRequest(action="reject"), idempotency_key="audit-real-decision",
        correlation_id=correlation,
    )
    row = await pool.fetchrow("SELECT * FROM audit_log WHERE correlation_id=$1", correlation)
    assert row["event_type"] == "triage_applied"
    assert row["entity_type"] == "paper" and row["entity_id"] == str(paper)
    assert row["tenant_id"] == tenant and row["user_id"] == user
    assert row["reason"] == "reject"
    assert len(await repository.list_audit(tenant_id=str(tenant), user_id=str(user))) == 1
    assert await repository.list_audit(tenant_id=str(tenant), user_id=str(uuid4())) == []


@pytest.mark.asyncio
async def test_missing_correlation_fails_before_any_mutation(pool):
    """Menolak korelasi kosong sebelum perubahan paper atau pencatatan audit."""
    tenant, user = uuid4(), uuid4()
    paper = await _paper(pool, tenant, user)
    repository = AsyncpgTriageRepository(pool, str(uuid4()))
    for correlation in (None, "", "invalid"):
        with pytest.raises(ValueError, match="correlation_id"):
            await repository.apply(
                tenant_id=str(tenant), user_id=str(user), paper_id=str(paper),
                request=TriageRequest(action="reject"), idempotency_key="missing-correlation",
                correlation_id=correlation,
            )
    assert await pool.fetchval("SELECT count(*) FROM audit_log") == 0
    assert await pool.fetchval("SELECT status::text FROM papers WHERE id=$1", paper) == "pending_triage"


@pytest.mark.asyncio
async def test_nested_sensitive_audit_metadata_is_redacted_on_production_read(pool):
    """Menyensor JSON tersimpan hingga daftar bersarang tanpa merusak metadata aman."""
    tenant, user = uuid4(), uuid4()
    metadata = {
        "user_action": "view_paper", "api_key": "fixture-sensitive",
        "nested": {"token": "fixture-token", "normal": "visible"},
        "items": [{"user_prompt": "fixture-prompt"}, {"authorization": "fixture-auth"}],
    }
    await pool.execute(
        "INSERT INTO audit_log(id,tenant_id,user_id,event_type,metadata,correlation_id) VALUES($1,$2,$3,'nested',$4::jsonb,$5)",
        uuid4(), tenant, user, json.dumps(metadata), uuid4(),
    )
    rows = await AsyncpgTriageRepository(pool, str(uuid4())).list_audit(
        tenant_id=str(tenant), user_id=str(user),
    )
    safe = rows[0]["metadata"]
    assert safe["user_action"] == "view_paper"
    assert safe["api_key"] == safe["nested"]["token"] == "***REDACTED***"
    assert safe["nested"]["normal"] == "visible"
    assert safe["items"] == [{"user_prompt": "***REDACTED***"}, {"authorization": "***REDACTED***"}]
    assert "fixture-" not in json.dumps(safe)
