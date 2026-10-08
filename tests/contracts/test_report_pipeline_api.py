"""Contract regression tests for the public v2 report API surface."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from contracts.api.v1.report_pipeline import (
    ReportArtifactRead,
    ReportGenerateRequest,
    ReportGenerationSubmission,
)
from contracts.report_formats import (
    REPORT_FORMAT_LABELS,
    SUPPORTED_PIPELINE_VERSIONS,
    format_label,
)


def test_v2_report_request_and_submission_are_strict_and_versioned():
    paper_id = uuid4()
    request = ReportGenerateRequest(paper_id=paper_id)
    submission = ReportGenerationSubmission(
        job_id=uuid4(), paper_id=paper_id, pipeline_version="html_single_paper_v2",
        status="queued", idempotency_key="idempotency-key-0001",
    )

    assert request.pipeline_version is None
    assert submission.status == "queued"
    with pytest.raises(ValidationError):
        ReportGenerateRequest(paper_id=paper_id, pipeline_version="legacy")


def test_all_supported_pipeline_versions_have_a_label_and_are_accepted():
    assert len(SUPPORTED_PIPELINE_VERSIONS) == 5
    assert set(SUPPORTED_PIPELINE_VERSIONS) == set(REPORT_FORMAT_LABELS)

    for pipeline_version in SUPPORTED_PIPELINE_VERSIONS:
        request = ReportGenerateRequest(paper_id=uuid4(), pipeline_version=pipeline_version)
        assert request.pipeline_version == pipeline_version
        assert format_label(pipeline_version) == REPORT_FORMAT_LABELS[pipeline_version]

    with pytest.raises(ValueError):
        format_label("unknown_format")


def test_public_artifact_cannot_include_unknown_internal_artifact_fields():
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ReportArtifactRead(
            report_id=uuid4(), paper_id=uuid4(), pipeline_version="html_single_paper_v2",
            markdown_content="# Source title", html_content="<article></article>",
            rendered_html_hash="sha256:" + "a" * 64, signal={},
            generated_at=datetime.now(timezone.utc), checkpoint_json={},
        )
