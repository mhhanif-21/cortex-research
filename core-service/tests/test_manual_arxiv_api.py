"""Contract tests for the authenticated public manual-Arxiv command."""

from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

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

