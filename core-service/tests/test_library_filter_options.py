"""Pengujian API untuk facet pustaka penuh dan filter format laporan stabil."""

from contracts.arxiv_catalog import ARXIV_TAXONOMY

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from contracts.api.v1.report_pipeline import ReportArtifactRead
from tests.test_report_pipeline_api import _headers, client_and_repo


def test_facets_include_categories_after_first_page_and_are_user_scoped(client_and_repo):
    """Pilihan kategori berasal dari semua laporan tanpa mencampur pengguna."""
    client, repo = client_and_repo
    timestamp = datetime(2026, 9, 1, tzinfo=timezone.utc)
    for index in range(31):
        report = ReportArtifactRead(
            report_id=uuid4(), paper_id=uuid4(), pipeline_version="html_single_paper_v2",
            markdown_content=f"# Report {index}", generated_at=timestamp + timedelta(minutes=index),
        )
        repo.publish_for_test(
            tenant_id="tenant-1", user_id="user-1", report=report, job_id=uuid4(),
            categories=[f"category-{index}"],
        )
    foreign = ReportArtifactRead(
        report_id=uuid4(), paper_id=uuid4(), pipeline_version="prose_summary_v1",
        markdown_content="# Foreign", generated_at=timestamp,
    )
    repo.publish_for_test(
        tenant_id="tenant-1", user_id="user-2", report=foreign, job_id=uuid4(),
        categories=["foreign-category"],
    )

    response = client.get("/v1/reports/facets", headers=_headers())

    assert response.status_code == 200
    body = response.json()
    assert body["categories"] == [group.name for group in ARXIV_TAXONOMY]
    assert body["formats"] == [
        {"pipeline_version": "html_single_paper_v2", "format_label": "Source Readthrough", "format_id": None}
    ]


def test_report_format_filter_uses_stable_pipeline_version_with_category(client_and_repo):
    """Filter format dan kategori diterapkan bersama dan menolak ID format invalid."""
    client, repo = client_and_repo
    timestamp = datetime(2026, 9, 1, tzinfo=timezone.utc)
    expected = ReportArtifactRead(
        report_id=uuid4(), paper_id=uuid4(), pipeline_version="prose_summary_v1",
        markdown_content="# Expected", generated_at=timestamp,
    )
    other_format = ReportArtifactRead(
        report_id=uuid4(), paper_id=uuid4(), pipeline_version="aspect_matrix_v1",
        markdown_content="# Other format", generated_at=timestamp + timedelta(minutes=1),
    )
    other_category = ReportArtifactRead(
        report_id=uuid4(), paper_id=uuid4(), pipeline_version="prose_summary_v1",
        markdown_content="# Other category", generated_at=timestamp + timedelta(minutes=2),
    )
    for report, categories in (
        (expected, ["ml"]), (other_format, ["ml"]), (other_category, ["systems"])
    ):
        repo.publish_for_test(
            tenant_id="tenant-1", user_id="user-1", report=report, job_id=uuid4(),
            categories=categories,
        )

    response = client.get(
        "/v1/reports?category=ml&pipeline_version=prose_summary_v1", headers=_headers()
    )
    invalid = client.get("/v1/reports?pipeline_version=unknown", headers=_headers())

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [str(expected.report_id)]
    assert invalid.status_code == 422
