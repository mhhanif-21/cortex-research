"""Core API regression tests for version-safe report generation and reads."""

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
from core_service.domain.report_pipeline_repository import (
    InMemoryReportPipelineRepository,
    set_report_pipeline_repo,
)


class _TokenVerifier(TokenVerifier):
    def verify(self, token: str) -> str:
        if token == "valid":
            return "user-1"
        raise InvalidTokenError()


class _Memberships(MembershipRepository):
    def get_principal(self, user_id: str):
        if user_id != "user-1":
            return None
        return Principal(
            user_id=user_id,
            scopes=[TenantScope(tenant_id="tenant-1", role=Role.OWNER, status=MembershipStatus.ACTIVE)],
        )


@pytest.fixture
def client_and_repo():
    repo = InMemoryReportPipelineRepository()
    set_auth_deps(_TokenVerifier(), _Memberships())
    set_report_pipeline_repo(repo)
    yield TestClient(create_app()), repo
    set_auth_deps(None, None)
    set_report_pipeline_repo(None)


def _headers() -> dict[str, str]:
    return {
        "Authorization": "Bearer valid",
        "X-Correlation-ID": str(uuid4()),
        "X-Idempotency-Key": "report-generation-key-0001",
    }


def test_generate_is_idempotent_and_pipeline_version_scoped(client_and_repo):
    client, _ = client_and_repo
    paper_id = uuid4()
    first = client.post("/v1/reports/generate", json={"paper_id": str(paper_id)}, headers=_headers())
    second = client.post("/v1/reports/generate", json={"paper_id": str(paper_id)}, headers=_headers())

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["job_id"] == second.json()["job_id"]
    assert first.json()["pipeline_version"] == "html_single_paper_v2"


def test_status_and_report_read_are_tenant_scoped_and_do_not_expose_private_artifacts(client_and_repo):
    client, repo = client_and_repo
    paper_id = uuid4()
    submission = client.post(
        "/v1/reports/generate", json={"paper_id": str(paper_id)}, headers=_headers()
    ).json()
    report = ReportArtifactRead(
        report_id=uuid4(), paper_id=paper_id, pipeline_version="html_single_paper_v2",
        markdown_content="# Original title", html_content="<article>safe</article>",
        rendered_html_hash="sha256:" + "a" * 64, signal={"main_topic": "safe"},
        generated_at=datetime.now(timezone.utc),
    )
    repo.publish_for_test(
        tenant_id="tenant-1", user_id="user-1", report=report, job_id=uuid4()
    )

    queued_status = client.get(f"/v1/reports/jobs/{submission['job_id']}", headers=_headers())
    read = client.get(f"/v1/reports/{report.report_id}", headers=_headers())

    assert queued_status.status_code == 200
    assert queued_status.json()["status"] == "queued"
    assert read.status_code == 200
    assert read.json()["html_content"] == "<article>safe</article>"
    assert "provider_summary" not in read.json()
    assert "checkpoint_json" not in read.json()


def test_report_list_is_scoped_and_uses_cursor_pagination(client_and_repo):
    client, repo = client_and_repo
    paper_ids = [uuid4() for _ in range(3)]
    generated = [
        datetime(2026, 1, 3, tzinfo=timezone.utc),
        datetime(2026, 1, 2, tzinfo=timezone.utc),
        datetime(2026, 1, 1, tzinfo=timezone.utc),
    ]
    for paper_id, generated_at in zip(paper_ids, generated):
        repo.publish_for_test(
            tenant_id="tenant-1",
            user_id="user-1",
            report=ReportArtifactRead(
                report_id=uuid4(),
                paper_id=paper_id,
                pipeline_version="html_single_paper_v2",
                markdown_content=f"# {paper_id}",
                html_content="<article>safe</article>",
                rendered_html_hash="sha256:" + "b" * 64,
                signal={},
                generated_at=generated_at,
            ),
            job_id=uuid4(),
        )

    first = client.get(
        "/v1/reports?page_size=2",
        headers=_headers(),
    )
    assert first.status_code == 200
    assert len(first.json()["items"]) == 2
    assert first.json()["next_cursor"]

    second = client.get(
        "/v1/reports?page_size=2&cursor=" + first.json()["next_cursor"],
        headers=_headers(),
    )
    assert second.status_code == 200
    assert len(second.json()["items"]) == 1
    assert second.json()["next_cursor"] is None


def test_report_list_rejects_malformed_cursor(client_and_repo):
    client, _ = client_and_repo
    response = client.get("/v1/reports?cursor=not-a-valid-cursor", headers=_headers())

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
