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

    async def submit(self, **kwargs):
        self.arguments = kwargs
        return ManualArxivResult(
            outcome="queued",
            paper_id=uuid4(),
            job_id=uuid4(),
            resolved_revision="v1",
            status="queued",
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
