"""Contract tests for the authenticated public manual-Arxiv command."""

from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from core_service.api import manual_arxiv
from core_service.api.dependencies import (
    InvalidTokenError,
    MembershipRepository,
    TokenVerifier,
    set_auth_deps,
)
from core_service.infrastructure.manual_arxiv_runtime import ManualArxivResult
from core_service.middleware.errors import ApplicationError, application_error_handler


class _Verifier(TokenVerifier):
    def verify(self, token: str) -> str:
        if token != "valid":
            raise InvalidTokenError()
        return "11111111-1111-1111-1111-111111111111"


class _Memberships(MembershipRepository):
    def get_principal(self, user_id: str):
        return Principal(
            user_id=user_id,
            scopes=[
                TenantScope(
                    tenant_id="22222222-2222-2222-2222-222222222222",
                    role=Role.OWNER,
                    status=MembershipStatus.ACTIVE,
                )
            ],
        )


class _RevokedMemberships(MembershipRepository):
    def get_principal(self, user_id: str):
        return Principal(
            user_id=user_id,
            scopes=[
                TenantScope(
                    tenant_id="22222222-2222-2222-2222-222222222222",
                    role=Role.OWNER,
                    status=MembershipStatus.REVOKED,
                )
            ],
        )


class _RecordingManualService:
    def __init__(self) -> None:
        self.arguments: dict[str, object] | None = None
        self.preview_args: dict[str, object] | None = None

    async def submit(self, **kwargs):
        self.arguments = kwargs
        return ManualArxivResult(
            outcome="queued",
            paper_id=uuid4(),
            job_id=uuid4(),
            resolved_revision="v1",
            status="queued",
        )

    async def preview(self, **kwargs):
        self.preview_args = kwargs
        from datetime import datetime, timezone
        from contracts.api.v1.manual_arxiv import (
            ManualArxivPreviewResponse,
            ManualArxivVersionOption,
        )
        return ManualArxivPreviewResponse(
            identifier="2401.12345",
            revision="v1",
            title="Preview Paper",
            authors=["Author One"],
            abstract_en="Abstract text",
            abstract_id="Teks abstrak",
            translation_status="azure_translate",
            version_options=[
                ManualArxivVersionOption(revision="v1", is_resolved=True)
            ],
            published_at=datetime.now(timezone.utc),
            withdrawn=False,
            has_html_source=True,
            source_mode="native_arxiv_html",
            existing_status="none",
        )


class _MissingManualService(_RecordingManualService):
    async def preview(self, **kwargs):
        from contracts.arxiv import ArxivNotFoundError
        raise ArxivNotFoundError("Arxiv paper not found")


class _ExcludedManualService(_RecordingManualService):
    async def submit(self, **kwargs):
        from core_service.infrastructure.manual_arxiv_runtime import ManualArxivExcludedError
        raise ManualArxivExcludedError("Paper ini ada dalam daftar pengecualian permanen Anda.")


@pytest.mark.parametrize("path", ["/v1/papers/manual", "/v1/papers/preview"])
@pytest.mark.parametrize("value", ["https://foreign.example/2401.12345", "paper 2401.12345",
    "2401.12345v0", "https://arxiv.org/abs/2401.12345?bad=true"])
def test_invalid_references_never_reach_authenticated_manual_service(path, value):
    """Batas HTTP menolak input invalid sebelum metadata, kuota, atau job diakses."""
    service = _RecordingManualService()
    set_auth_deps(_Verifier(), _Memberships())
    manual_arxiv.set_manual_arxiv_service(service)
    app = FastAPI()
    app.include_router(manual_arxiv.router)
    try:
        response = TestClient(app).post(path, json={"arxiv_input": value}, headers={
            "Authorization": "Bearer valid", "X-Idempotency-Key": "invalid-reference-test"})
        assert response.status_code == 422
        assert service.arguments is None
        assert service.preview_args is None
    finally:
        manual_arxiv.set_manual_arxiv_service(None)
        set_auth_deps(None, None)


def test_manual_arxiv_scope_comes_from_context_and_header_not_client_body():
    service = _RecordingManualService()
    set_auth_deps(_Verifier(), _Memberships())
    manual_arxiv.set_manual_arxiv_service(service)
    app = FastAPI()
    app.include_router(manual_arxiv.router)
    try:
        response = TestClient(app).post(
            "/v1/papers/manual",
            json={"arxiv_input": "2401.12345", "withdrawn_confirmation": False},
            headers={
                "Authorization": "Bearer valid",
                "X-Correlation-ID": str(uuid4()),
                "X-Idempotency-Key": "manual-arxiv-command-0001",
            },
        )
    finally:
        manual_arxiv.set_manual_arxiv_service(None)
        set_auth_deps(None, None)

    assert response.status_code == 202
    assert service.arguments is not None
    assert service.arguments["tenant_id"] == "22222222-2222-2222-2222-222222222222"
    assert service.arguments["user_id"] == "11111111-1111-1111-1111-111111111111"
    assert service.arguments["idempotency_key"] == "manual-arxiv-command-0001"


def test_manual_arxiv_preview_rejects_revoked_membership():
    service = _RecordingManualService()
    set_auth_deps(_Verifier(), _RevokedMemberships())
    manual_arxiv.set_manual_arxiv_service(service)
    app = FastAPI()
    app.add_exception_handler(ApplicationError, application_error_handler)
    app.include_router(manual_arxiv.router)
    try:
        response = TestClient(app).post(
            "/v1/papers/preview",
            json={"arxiv_input": "2401.12345"},
            headers={"Authorization": "Bearer valid"},
        )
    finally:
        manual_arxiv.set_manual_arxiv_service(None)
        set_auth_deps(None, None)

    assert response.status_code == 403
    assert service.preview_args is None


def test_manual_arxiv_preview_endpoint():
    service = _RecordingManualService()
    set_auth_deps(_Verifier(), _Memberships())
    manual_arxiv.set_manual_arxiv_service(service)
    app = FastAPI()
    app.include_router(manual_arxiv.router)
    try:
        response = TestClient(app).post(
            "/v1/papers/preview",
            json={"arxiv_input": "2401.12345"},
            headers={
                "Authorization": "Bearer valid",
            },
        )
    finally:
        manual_arxiv.set_manual_arxiv_service(None)
        set_auth_deps(None, None)

    assert response.status_code == 200
    data = response.json()
    assert data["identifier"] == "2401.12345"
    assert data["has_html_source"] is True
    assert data["existing_status"] == "none"
    assert data["abstract_id"] == "Teks abstrak"
    assert data["translation_status"] == "azure_translate"
    assert data["version_options"] == [{"revision": "v1", "is_resolved": True}]
    assert service.preview_args is not None
    assert service.preview_args["tenant_id"] == "22222222-2222-2222-2222-222222222222"
    assert service.preview_args["user_id"] == "11111111-1111-1111-1111-111111111111"


def _post_preview(service, arxiv_input: str):
    set_auth_deps(_Verifier(), _Memberships())
    manual_arxiv.set_manual_arxiv_service(service)
    app = FastAPI()
    app.add_exception_handler(ApplicationError, application_error_handler)
    app.include_router(manual_arxiv.router)
    try:
        return TestClient(app).post(
            "/v1/papers/preview",
            json={"arxiv_input": arxiv_input},
            headers={"Authorization": "Bearer valid"},
        )
    finally:
        manual_arxiv.set_manual_arxiv_service(None)
        set_auth_deps(None, None)


def test_manual_arxiv_preview_rejects_invalid_identifier():
    response = _post_preview(_RecordingManualService(), "not-an-arxiv-id")
    assert response.status_code == 422


def test_manual_arxiv_preview_not_found_returns_404():
    response = _post_preview(_MissingManualService(), "2401.12345")
    assert response.status_code == 404


def test_manual_arxiv_submit_excluded_paper_returns_422():
    set_auth_deps(_Verifier(), _Memberships())
    manual_arxiv.set_manual_arxiv_service(_ExcludedManualService())
    app = FastAPI()
    app.add_exception_handler(ApplicationError, application_error_handler)
    app.include_router(manual_arxiv.router)
    try:
        response = TestClient(app).post(
            "/v1/papers/manual",
            json={"arxiv_input": "2401.12345", "withdrawn_confirmation": False},
            headers={
                "Authorization": "Bearer valid",
                "X-Idempotency-Key": "manual-arxiv-excluded-0001",
            },
        )
    finally:
        manual_arxiv.set_manual_arxiv_service(None)
        set_auth_deps(None, None)
    assert response.status_code == 422



@pytest.fixture
def version_cache(monkeypatch):
    """Mengisolasi cache global tanpa menyimpan task atau data antarskenario."""
    from types import SimpleNamespace
    from core_service.infrastructure import manual_arxiv_versions as versions

    clock = [1000.0]
    versions._VERSION_HISTORY_CACHE.clear()
    monkeypatch.setattr(versions, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(versions, "_VERSION_HISTORY_CAPACITY", 2)
    yield versions, clock
    versions._VERSION_HISTORY_CACHE.clear()
    assert not versions._VERSION_HISTORY_INFLIGHT


@pytest.mark.asyncio
async def test_version_cache_evicts_lru_and_expired_entries(version_cache, monkeypatch):
    """Cache menjaga versi tepat, kapasitas dua, recency dan expiry pada batas TTL."""
    versions, clock = version_cache
    calls = []

    def fetch(identifier):
        """Menggantikan hanya pengambilan HTML riwayat versi upstream."""
        calls.append(identifier)
        return ("v3", "v1") if identifier.endswith("00001") else ("v2", "v1")

    monkeypatch.setattr(versions, "_fetch_live_version_history", fetch)
    assert await versions._live_version_history("2601.00001") == ("v3", "v1")
    await versions._live_version_history("2601.00002")
    assert await versions._live_version_history("2601.00001") == ("v3", "v1")
    await versions._live_version_history("2601.00003")
    assert list(versions._VERSION_HISTORY_CACHE) == ["2601.00001", "2601.00003"]
    assert calls.count("2601.00001") == 1
    clock[0] += versions._VERSION_HISTORY_TTL_SECONDS
    await versions._live_version_history("2601.00001")
    assert list(versions._VERSION_HISTORY_CACHE) == ["2601.00001"]
    assert calls.count("2601.00001") == 2


@pytest.mark.asyncio
async def test_version_cache_upstream_failure_preserves_other_valid_entry(version_cache, monkeypatch):
    """Kegagalan upstream tidak menghapus entry sah atau menyimpan hasil kosong sebagai sukses."""
    versions, clock = version_cache
    failing = [False]
    calls = []

    def fetch(identifier):
        """Menyediakan versi valid atau kegagalan jaringan terkontrol."""
        calls.append(identifier)
        if failing[0]:
            raise OSError("upstream unavailable")
        return ("v2", "v1")

    monkeypatch.setattr(versions, "_fetch_live_version_history", fetch)
    await versions._live_version_history("2601.00001")
    failing[0] = True
    assert await versions._live_version_history("2601.00002") == ()
    assert await versions._live_version_history("2601.00001") == ("v2", "v1")
    assert calls.count("2601.00001") == 1
    assert "2601.00002" not in versions._VERSION_HISTORY_CACHE
    clock[0] += versions._VERSION_HISTORY_TTL_SECONDS
    assert await versions._live_version_history("2601.00001") == ()
    assert not versions._VERSION_HISTORY_CACHE


@pytest.mark.asyncio
async def test_concurrent_version_lookup_shares_io_and_survives_one_cancelled_waiter(version_cache, monkeypatch):
    """Lookup identik hanya melakukan satu I/O meskipun satu pemanggil membatalkan request."""
    import asyncio
    from threading import Event

    versions, _clock = version_cache
    entered, release = Event(), Event()
    calls = []

    def fetch(identifier):
        """Menahan batas upstream sampai waiter lain bergabung pada task yang sama."""
        calls.append(identifier)
        entered.set()
        assert release.wait(2)
        return ("v4", "v2", "v1")

    monkeypatch.setattr(versions, "_fetch_live_version_history", fetch)
    tasks = [asyncio.create_task(versions._live_version_history("2601.00001")) for _ in range(3)]
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        tasks[0].cancel()
        with pytest.raises(asyncio.CancelledError):
            await tasks[0]
        release.set()
        assert await asyncio.gather(*tasks[1:]) == [("v4", "v2", "v1")] * 2
        assert calls == ["2601.00001"]
    finally:
        release.set()
        await asyncio.gather(*tasks, return_exceptions=True)
