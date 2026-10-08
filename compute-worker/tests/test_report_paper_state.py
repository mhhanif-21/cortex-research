"""Unit coverage for report paper-state business key parsing."""

from __future__ import annotations

from uuid import uuid4

from compute_worker.repository.report_paper_state import report_paper_id


def test_report_paper_id_accepts_every_supported_pipeline_version():
    paper_id = uuid4()
    for version in (
        "html_single_paper_v2",
        "prose_summary_v1",
        "aspect_matrix_v1",
        "number_facts_v1",
        "critical_review_v1",
    ):
        assert report_paper_id(f"report:{version}:{paper_id}") == paper_id


def test_report_paper_id_rejects_unknown_or_malformed_keys():
    paper_id = uuid4()
    assert report_paper_id(None) is None
    assert report_paper_id("report:unknown_v9:" + str(paper_id)) is None
    assert report_paper_id("report:html_single_paper_v2:not-a-uuid") is None
    assert report_paper_id("translation_batch:topic:1") is None
