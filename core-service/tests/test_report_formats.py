"""Uji kontrak daftar format laporan tersimpan yang terisolasi."""

from datetime import datetime, timezone
from uuid import uuid4

from contracts.api.v1.report_pipeline import ReportArtifactRead
from tests.test_report_pipeline_api import _headers, client_and_repo


def _publish(repo, paper_id, version, *, status="report_ready", deleted=False):
    """Menerbitkan satu artefak teruji dengan status library tertentu."""
    report = ReportArtifactRead(
        report_id=uuid4(),
        paper_id=paper_id,
        pipeline_version=version,
        markdown_content="# Committed report",
        generated_at=datetime.now(timezone.utc),
    )
    repo.publish_for_test(
        tenant_id="tenant-1", user_id="user-1", report=report, job_id=uuid4(), status=status
    )
    repo._metadata[("tenant-1", "user-1", report.report_id)]["deleted"] = deleted
    return report


def test_lists_only_ready_formats_and_supports_multiple_formats(client_and_repo):
    client, repo = client_and_repo
    paper_id = uuid4()
    ready = [
        _publish(repo, paper_id, "prose_summary_v1"),
        _publish(repo, paper_id, "aspect_matrix_v1"),
    ]
    _publish(repo, paper_id, "number_facts_v1", status="running")
    _publish(repo, paper_id, "critical_review_v1", deleted=True)

    response = client.get(f"/v1/papers/{paper_id}/report-formats", headers=_headers())

    assert response.status_code == 200
    payload = response.json()["items"]
    assert {item["report_id"] for item in payload} == {str(item.report_id) for item in ready}
    assert {item["pipeline_version"] for item in payload} == {
        "prose_summary_v1", "aspect_matrix_v1"
    }
    assert all(item["format_label"] and item["generated_at"] for item in payload)


def test_formats_are_hidden_across_user_scope(client_and_repo):
    client, repo = client_and_repo
    paper_id = uuid4()
    report = ReportArtifactRead(
        report_id=uuid4(), paper_id=paper_id, pipeline_version="prose_summary_v1",
        markdown_content="# Other owner", generated_at=datetime.now(timezone.utc),
    )
    repo.publish_for_test(
        tenant_id="tenant-1", user_id="user-2", report=report, job_id=uuid4()
    )

    response = client.get(f"/v1/papers/{paper_id}/report-formats", headers=_headers())

    assert response.status_code == 404


def test_formats_reject_malformed_paper_uuid(client_and_repo):
    client, _ = client_and_repo

    response = client.get("/v1/papers/not-a-uuid/report-formats", headers=_headers())

    assert response.status_code == 422
