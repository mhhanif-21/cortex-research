"""Fail-closed resume boundaries for the isolated v2 graph."""

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from compute_worker.domain.v2_report_checkpoint import (
    V2CheckpointError,
    V2ReportCheckpoint,
    validate_v2_resume,
)


def _checkpoint() -> V2ReportCheckpoint:
    now = datetime.now(timezone.utc)
    checkpoint = V2ReportCheckpoint(
        run_id=uuid4(), job_id=uuid4(), tenant_id=uuid4(), user_id=uuid4(),
        source_hash="sha256:" + "a" * 64, completed_stages=("1a_content_plan",),
        next_stage="1b_structure_plan", checkpoint_hash="", created_at=now, updated_at=now,
    )
    return replace(checkpoint, checkpoint_hash=checkpoint.compute_hash())


def test_v2_resume_accepts_exact_graph_scope_and_normalized_source():
    checkpoint = _checkpoint()

    validate_v2_resume(
        checkpoint,
        expected_job_id=checkpoint.job_id,
        expected_tenant_id=checkpoint.tenant_id,
        expected_user_id=checkpoint.user_id,
        expected_source_hash=checkpoint.source_hash,
    )


@pytest.mark.parametrize(
    "mutation,expected_source_hash,error",
    [
        (lambda value: replace(value, pipeline_version="html_single_paper_v2"), "sha256:" + "b" * 64, "normalized source changed"),
        (lambda value: replace(value, graph_version="html-single-paper-graph-v3"), "sha256:" + "a" * 64, "hash is invalid"),
    ],
)
def test_v2_resume_fails_closed_when_source_or_checkpoint_changes(mutation, expected_source_hash, error):
    checkpoint = mutation(_checkpoint())

    with pytest.raises(V2CheckpointError, match=error):
        validate_v2_resume(
            checkpoint,
            expected_job_id=checkpoint.job_id,
            expected_tenant_id=checkpoint.tenant_id,
            expected_user_id=checkpoint.user_id,
            expected_source_hash=expected_source_hash,
        )


def test_v2_resume_rejects_pipeline_version_before_execution():
    checkpoint = _checkpoint()

    with pytest.raises(V2CheckpointError, match="pipeline version mismatch"):
        validate_v2_resume(
            checkpoint,
            expected_job_id=checkpoint.job_id,
            expected_tenant_id=checkpoint.tenant_id,
            expected_user_id=checkpoint.user_id,
            expected_source_hash=checkpoint.source_hash,
            expected_pipeline_version="legacy",
        )
