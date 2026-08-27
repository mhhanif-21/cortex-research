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


def test_v2_report_request_and_submission_are_strict_and_versioned():
    paper_id = uuid4()
    request = ReportGenerateRequest(paper_id=paper_id)
    submission = ReportGenerationSubmission(
        job_id=uuid4(), paper_id=paper_id, pipeline_version="html_single_paper_v2",
        status="queued", idempotency_key="idempotency-key-0001",
    )

    assert request.pipeline_version == "html_single_paper_v2"
    assert submission.status == "queued"
    with pytest.raises(ValidationError):
        ReportGenerateRequest(paper_id=paper_id, pipeline_version="legacy")


def test_public_artifact_cannot_include_unknown_internal_artifact_fields():
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ReportArtifactRead(
            report_id=uuid4(), paper_id=uuid4(), pipeline_version="html_single_paper_v2",
            markdown_content="# Source title", html_content="<article></article>",
            rendered_html_hash="sha256:" + "a" * 64, signal={},
            generated_at=datetime.now(timezone.utc), checkpoint_json={},
        )
