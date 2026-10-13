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
from core_service.domain.report_pipeline_repository import set_report_pipeline_repo
from tests.support_report_pipeline_in_memory import InMemoryReportPipelineRepository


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


def test_generate_reuses_active_job_across_idempotency_keys(client_and_repo):
    client, _ = client_and_repo
    paper_id = uuid4()
    first = client.post("/v1/reports/generate", json={"paper_id": str(paper_id)}, headers=_headers())
    other_headers = _headers()
    other_headers["X-Idempotency-Key"] = "report-generation-key-0002"
    second = client.post("/v1/reports/generate", json={"paper_id": str(paper_id)}, headers=other_headers)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["job_id"] == second.json()["job_id"]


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


def _publish_metadata_report(repo, *, paper_id, generated_at, title, markdown=None, **metadata):
    report_id = uuid4()
    repo.publish_for_test(
        tenant_id="tenant-1",
        user_id="user-1",
        report=ReportArtifactRead(
            report_id=report_id,
            paper_id=paper_id,
            pipeline_version="html_single_paper_v2",
            markdown_content=markdown or f"# {title}",
            html_content="<article>safe</article>",
            rendered_html_hash="sha256:" + "c" * 64,
            signal={},
            generated_at=generated_at,
        ),
        job_id=uuid4(),
        title=title,
        **metadata,
    )
    return report_id


def test_report_list_filters_match_sql_semantics(client_and_repo):
    client, repo = client_and_repo
    base = datetime(2026, 2, 10, tzinfo=timezone.utc)
    matching = _publish_metadata_report(
        repo, paper_id=uuid4(), generated_at=base, title="Hidden needle title",
        markdown="# Other heading\n\nBody without the needle.",
        categories=["ml"], relevance_tags=["retrieval"], contribution_types=["method"],
        rating=9,
    )
    second = _publish_metadata_report(
        repo, paper_id=uuid4(), generated_at=base, title="Second report",
        categories=["ml"], relevance_tags=["survey"], contribution_types=["method"],
        rating=3,
    )
    failed = _publish_metadata_report(
        repo, paper_id=uuid4(), generated_at=base, title="Failed report",
        categories=["ml"], relevance_tags=["retrieval"], contribution_types=["method"],
        rating=9, status="failed",
    )

    keyword_hit = client.get("/v1/reports?keyword=needle", headers=_headers())
    assert [item["id"] for item in keyword_hit.json()["items"]] == [str(matching)]

    tag_hit = client.get("/v1/reports?relevance_tag=retrieval", headers=_headers())
    assert {item["id"] for item in tag_hit.json()["items"]} == {str(matching)}

    no_hit = client.get("/v1/reports?relevance_tag=missing", headers=_headers())
    assert no_hit.json()["items"] == []

    ready_only = client.get("/v1/reports?status=report_ready", headers=_headers())
    assert {item["id"] for item in ready_only.json()["items"]} == {str(matching), str(second)}

    failed_only = client.get("/v1/reports?status=failed", headers=_headers())
    assert [item["id"] for item in failed_only.json()["items"]] == [str(failed)]


def test_report_list_combined_filters_span_cursor_pages_without_duplicates(client_and_repo):
    client, repo = client_and_repo
    matching_ids = set()
    for index in range(5):
        matching_ids.add(
            _publish_metadata_report(
                repo, paper_id=uuid4(),
                generated_at=datetime(2026, 3, index + 1, tzinfo=timezone.utc),
                title=f"Relevance report {index}",
                categories=["ml"], relevance_tags=["retrieval"],
                contribution_types=["method"], rating=8 + (index % 2),
            )
        )
    _publish_metadata_report(
        repo, paper_id=uuid4(), generated_at=datetime(2026, 3, 9, tzinfo=timezone.utc),
        title="Unrelated report", categories=["physics"], relevance_tags=["survey"],
        contribution_types=["dataset"], rating=2,
    )

    collected: list[str] = []
    cursor = None
    for _ in range(4):
        suffix = f"&cursor={cursor}" if cursor else ""
        page = client.get(
            "/v1/reports?page_size=2&relevance_tag=retrieval&min_rating=8&category=ml"
            f"&contribution_type=method{suffix}",
            headers=_headers(),
        )
        assert page.status_code == 200
        body = page.json()
        collected.extend(item["id"] for item in body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            break

    assert len(collected) == len(set(collected))
    assert set(collected) == {str(report_id) for report_id in matching_ids}


def test_rating_requires_json_body_and_bounds_score(client_and_repo):
    client, repo = client_and_repo
    report_id = _publish_metadata_report(
        repo, paper_id=uuid4(), generated_at=datetime(2026, 4, 1, tzinfo=timezone.utc),
        title="Rated report",
    )

    missing_body = client.put(f"/v1/reports/{report_id}/rating", headers=_headers())
    assert missing_body.status_code == 422

    too_low = client.put(f"/v1/reports/{report_id}/rating", json={"score": 0}, headers=_headers())
    too_high = client.put(f"/v1/reports/{report_id}/rating", json={"score": 11}, headers=_headers())
    assert too_low.status_code == 422
    assert too_high.status_code == 422

    saved = client.put(f"/v1/reports/{report_id}/rating", json={"score": 7}, headers=_headers())
    assert saved.status_code == 200
    assert saved.json() == {"report_id": str(report_id), "score": 7}

    repeated = client.put(f"/v1/reports/{report_id}/rating", json={"score": 7}, headers=_headers())
    assert repeated.status_code == 200
    listed = client.get(f"/v1/reports?min_rating=7", headers=_headers())
    assert listed.json()["items"][0]["rating"] == 7
    reloaded = client.get(f"/v1/reports/{report_id}", headers=_headers())
    assert reloaded.status_code == 200
    assert reloaded.json()["rating"] == 7

    unknown = client.put(f"/v1/reports/{uuid4()}/rating", json={"score": 7}, headers=_headers())
    assert unknown.status_code == 404


def test_get_status_returns_retryable_status_with_retry_metadata(client_and_repo):
    from contracts.api.v1.report_pipeline import ReportPipelineStatus

    client, repo = client_and_repo
    paper_id = uuid4()
    job_id = uuid4()
    repo._statuses[("tenant-1", "user-1", job_id)] = ReportPipelineStatus(
        job_id=job_id,
        paper_id=paper_id,
        pipeline_version="html_single_paper_v2",
        status="retryable",
        failure_code="PROVIDER_TIMEOUT",
        attempts_today=1,
        max_attempts_per_day=3,
        can_retry_now=True,
        error_reason="Provider timed out during stage 2",
        updated_at=datetime.now(timezone.utc),
    )

    status_resp = client.get(f"/v1/reports/jobs/{job_id}", headers=_headers())
    assert status_resp.status_code == 200
    data = status_resp.json()
    assert data["status"] == "retryable"
    assert data["failure_code"] == "PROVIDER_TIMEOUT"
    assert data["attempts_today"] == 1
    assert data["max_attempts_per_day"] == 3
    assert data["can_retry_now"] is True

    # Test manual retry
    retry_resp = client.post(f"/v1/reports/jobs/{job_id}/retry", headers=_headers())
    assert retry_resp.status_code == 200
    retry_data = retry_resp.json()
    assert retry_data["status"] == "queued"
    assert retry_data["can_retry_now"] is False

