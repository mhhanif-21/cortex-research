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
        from contracts.api.v1.manual_arxiv import ManualArxivPreviewResponse
        return ManualArxivPreviewResponse(
            identifier="2401.12345",
            revision="v1",
            title="Preview Paper",
            authors=["Author One"],
            abstract_en="Abstract text",
            published_at=datetime.now(timezone.utc),
            withdrawn=False,
            has_html_source=True,
            source_mode="native_arxiv_html",
            existing_status="none",
        )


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
    assert service.preview_args is not None
    assert service.preview_args["tenant_id"] == "22222222-2222-2222-2222-222222222222"
    assert service.preview_args["user_id"] == "11111111-1111-1111-1111-111111111111"

