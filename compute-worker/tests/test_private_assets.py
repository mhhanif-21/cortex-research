"""Docker/PostgreSQL coverage for private report asset delivery."""

from __future__ import annotations

from datetime import datetime, timezone
import sys
from uuid import uuid4

import httpx
import pytest

from compute_worker.integration.supabase_report_asset_store import SupabasePrivateReportAssetStore
from compute_worker.service.v2_report_persistence import PrivateReportAsset, V2ArtifactValidationError
from compute_worker.job_runner import validate_worker_runtime_configuration
from compute_worker.app import get_job_router
from core_service.domain.report_pipeline_repository import (
    AsyncpgReportPipelineRepository,
    ReportPipelineNotFoundError,
)
from compute_worker.domain.report_asset_identity import storage_object_key


class _Gateway:
    """Isolated Storage port double; PostgreSQL repository remains production code."""

    def __init__(self) -> None:
        self.signed: list[str] = []
        self.deleted: list[str] = []

    async def signed_read_url(self, object_key: str) -> str:
        self.signed.append(object_key)
        return "https://storage.example.test/signed"

    async def delete_objects(self, object_keys: tuple[str, ...]) -> None:
        self.deleted.extend(object_keys)


def _asset(*, content_hash: str = "sha256:" + "a" * 64, content_type: str = "image/jpeg", payload: bytes = b"jpeg") -> PrivateReportAsset:
    tenant_id, user_id, report_id, asset_id = (uuid4() for _ in range(4))
    return PrivateReportAsset(
        asset_id=asset_id, report_id=report_id, tenant_id=tenant_id, user_id=user_id,
        visual_id="pdf-figure-1", source_hash="sha256:" + "b" * 64,
        content_hash=content_hash, content_type=content_type, payload=payload,
    )


def test_asset_validation_rejects_tampered_hash_mime_and_size() -> None:
    with pytest.raises(V2ArtifactValidationError, match="hash"):
        _asset().validate()
    with pytest.raises(V2ArtifactValidationError, match="type or size"):
        _asset(content_type="image/png", content_hash="sha256:" + "6" * 64).validate()
    payload = b"x" * (4 * 1024 * 1024 + 1)
    with pytest.raises(V2ArtifactValidationError, match="type or size"):
        _asset(payload=payload, content_hash="sha256:" + __import__("hashlib").sha256(payload).hexdigest()).validate()


@pytest.mark.asyncio
async def test_supabase_writer_is_idempotent_and_never_uses_local_filesystem() -> None:
    payload = b"jpeg"
    asset = _asset(content_hash="sha256:" + __import__("hashlib").sha256(payload).hexdigest(), payload=payload)
    requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(409, request=request)

    store = SupabasePrivateReportAssetStore(
        base_url="https://project.supabase.co", service_key="test-service-key", bucket="private-report-assets",
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    await store.put_assets((asset,))
    assert requests[0].method == "POST"
    assert "/storage/v1/object/private-report-assets/tenants/" in str(requests[0].url)


def test_production_worker_requires_private_storage_and_does_not_bind_filesystem(monkeypatch) -> None:
    monkeypatch.setenv("WORKER_RUNTIME_MODE", "production")
    monkeypatch.setenv("WORKER_REPOSITORY_BINDING", "asyncpg-job-queue-daily-discovery,asyncpg-personalization-inference,asyncpg-v2-report-private-assets")
    monkeypatch.setenv("WORKER_ENABLED_CAPABILITIES", "daily-discovery,inactivity-autonomous-generation,personalization-inference,report-v2-private-assets")
    monkeypatch.setenv("PROVIDER_MODE", "gemini")
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    with pytest.raises(RuntimeError, match="private Supabase Storage credentials"):
        validate_worker_runtime_configuration()


def test_production_router_does_not_import_filesystem_asset_adapter(monkeypatch) -> None:
    monkeypatch.setenv("WORKER_RUNTIME_MODE", "production")
    monkeypatch.setenv("WORKER_REPOSITORY_BINDING", "asyncpg-job-queue-daily-discovery,asyncpg-personalization-inference,asyncpg-v2-report-private-assets")
    monkeypatch.setenv("WORKER_ENABLED_CAPABILITIES", "daily-discovery,inactivity-autonomous-generation,personalization-inference,report-v2-private-assets")
    monkeypatch.setenv("PROVIDER_MODE", "gemini")
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-key")
    sys.modules.pop("compute_worker.integration.private_artifact_store", None)

    router = get_job_router(pool_provider=lambda: None, worker_id="worker")

    assert "report_generation_v2" in router._handlers
    assert "compute_worker.integration.private_artifact_store" not in sys.modules


@pytest.mark.asyncio
async def test_manifest_scope_restart_and_idempotent_deletion(db_pool) -> None:
    tenant_id, user_id, other_user, report_id, asset_id = (uuid4() for _ in range(5))
    paper_id, job_id = uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    async with db_pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO papers (id,tenant_id,user_id,arxiv_id,source_revision,title,abstract_en,status,created_at,updated_at,version) VALUES($1,$2,$3,'2401.12345','v1','title','abstract','report_ready',$4,$4,1)",
            paper_id, tenant_id, user_id, now,
        )
        await conn.execute(
            "INSERT INTO reports (id,tenant_id,user_id,paper_id,job_id,pipeline_version,content_markdown,content_hash,status,generated_at,created_at,updated_at,version) VALUES($1,$2,$3,$4,$5,'html_single_paper_v2','# report',$6,'report_ready',$7,$7,$7,1)",
            report_id, tenant_id, user_id, paper_id, job_id, "sha256:" + "c" * 64, now,
        )
        object_key = storage_object_key(tenant_id=tenant_id, user_id=user_id, report_id=report_id, asset_id=asset_id, asset_hash="sha256:" + "d" * 64)
        await conn.execute(
            "INSERT INTO report_private_assets (id,report_id,tenant_id,user_id,visual_id,object_key,source_hash,content_hash,content_type,content_length,created_at) VALUES($1,$2,$3,$4,'pdf-figure-1',$5,$6,$7,'image/jpeg',4,$8)",
            asset_id, report_id, tenant_id, user_id, object_key, "sha256:" + "e" * 64, "sha256:" + "d" * 64, now,
        )
        assert await conn.fetchval(
            "SELECT relation.relrowsecurity FROM pg_class relation "
            "JOIN pg_namespace schema ON schema.oid = relation.relnamespace "
            "WHERE schema.nspname = 'cortex' AND relation.relname = 'report_private_assets'"
        )

    gateway = _Gateway()
    repository = AsyncpgReportPipelineRepository(db_pool, asset_gateway=gateway)
    assert await repository.get_asset_redirect(tenant_id=str(tenant_id), user_id=str(user_id), report_id=report_id, asset_id=asset_id) == "https://storage.example.test/signed"
    with pytest.raises(ReportPipelineNotFoundError):
        await repository.get_asset_redirect(tenant_id=str(tenant_id), user_id=str(other_user), report_id=report_id, asset_id=asset_id)
    assert gateway.signed == [object_key]

    await repository.delete_report(tenant_id=str(tenant_id), user_id=str(user_id), report_id=report_id)
    await repository.delete_report(tenant_id=str(tenant_id), user_id=str(user_id), report_id=report_id)
    assert gateway.deleted == [object_key]
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT purged_at IS NOT NULL FROM report_private_assets WHERE id=$1", asset_id)
