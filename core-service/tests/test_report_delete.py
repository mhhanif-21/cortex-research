"""Core API regression tests for tenant-scoped report deletion."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from contracts.api.v1.report_pipeline import ReportArtifactRead
from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from core_service.api.dependencies import (
    InvalidTokenError,
    MembershipRepository,
    TokenVerifier,
    set_auth_deps,
)
from core_service.app import create_app
from core_service.domain.report_pipeline_repository import set_report_pipeline_repo
from tests.support_report_pipeline_in_memory import InMemoryReportPipelineRepository


class _TokenVerifier(TokenVerifier):
    def verify(self, token: str) -> str:
        if token == "valid-token-u1":
            return "u1"
        raise InvalidTokenError()


class _Memberships(MembershipRepository):
    def get_principal(self, user_id: str):
        if user_id == "u1":
            return Principal(
                user_id="u1",
                scopes=[
                    TenantScope(
                        tenant_id="t1",
                        role=Role.OWNER,
                        status=MembershipStatus.ACTIVE,
                    )
                ],
            )
        return None


@pytest.fixture
def client_and_repo():
    repo = InMemoryReportPipelineRepository()
    set_auth_deps(_TokenVerifier(), _Memberships())
    set_report_pipeline_repo(repo)
    yield TestClient(create_app()), repo
    set_auth_deps(None, None)
    set_report_pipeline_repo(None)


def _seed_report(repo, *, tenant_id: str, user_id: str):
    report = ReportArtifactRead(
        report_id=uuid4(),
        paper_id=uuid4(),
        pipeline_version="html_single_paper_v2",
        markdown_content="# Scoped report",
        html_content="<article>safe</article>",
        rendered_html_hash="sha256:" + "c" * 64,
        signal={"main_topic": "safe"},
        generated_at=datetime.now(timezone.utc),
    )
    repo.publish_for_test(
        tenant_id=tenant_id, user_id=user_id, report=report, job_id=uuid4()
    )
    return report.report_id


def _headers() -> dict[str, str]:
    return {
        "Authorization": "Bearer valid-token-u1",
        "X-Correlation-ID": str(uuid4()),
        "X-Idempotency-Key": str(uuid4()),
    }


def test_delete_report_requires_auth(client_and_repo):
    client, _ = client_and_repo
    response = client.delete(
        f"/v1/reports/{uuid4()}", headers={"X-Correlation-ID": str(uuid4())}
    )
    assert response.status_code == 401


def test_scoped_report_is_deleted_and_unreadable(client_and_repo):
    client, repo = client_and_repo
    report_id = _seed_report(repo, tenant_id="t1", user_id="u1")

    deleted = client.delete(f"/v1/reports/{report_id}", headers=_headers())
    assert deleted.status_code == 204

    read = client.get(f"/v1/reports/{report_id}", headers=_headers())
    assert read.status_code == 404


def test_cross_tenant_report_is_not_deletable(client_and_repo):
    client, repo = client_and_repo
    report_id = _seed_report(repo, tenant_id="t2", user_id="u2")

    response = client.delete(f"/v1/reports/{report_id}", headers=_headers())
    assert response.status_code == 404


def test_repeat_delete_returns_not_found(client_and_repo):
    client, repo = client_and_repo
    report_id = _seed_report(repo, tenant_id="t1", user_id="u1")

    first = client.delete(f"/v1/reports/{report_id}", headers=_headers())
    second = client.delete(f"/v1/reports/{report_id}", headers=_headers())

    assert first.status_code == 204
    assert second.status_code == 404
