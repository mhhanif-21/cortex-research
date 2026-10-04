"""S5A-T10 local report/status/notification persistence regressions."""

from __future__ import annotations

import hashlib
import json
from uuid import uuid4

import pytest

from contracts.report_schemas import CompressedSignalOutput, ReportDraftOutput
from compute_worker.domain.private_artifact import PrivateArtifactError
from compute_worker.integration.private_artifact_store import InMemoryPrivateArtifactStore
from compute_worker.service.local_report_persistence import (
    LocalReportOutcomeWriter,
    LocalReportPersistenceError,
    resolve_report_identity,
)
from compute_worker.service.report_source_resolver import ReportSourceBundle
from compute_worker.service.report_state_graph import ReportGraphResult


def _source() -> ReportSourceBundle:
    metadata = """
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>https://arxiv.org/abs/2502.07071v3</id>
        <title>  A Private Paper: Safe Persistence  </title>
      </entry>
    </feed>
    """
    return ReportSourceBundle(
        source_ref="private://sources/2502.07071/v3/provenance/source.json",
        source_id="arxiv:2502.07071v3",
        revision="v3",
        source_hash="sha256:" + "1" * 64,
        paper_text="Private paper text.",
        metadata_text=metadata,
        evidence_refs=(),
        comparators={},
    )


def _success_result() -> ReportGraphResult:
    return ReportGraphResult(
        status="SUCCEEDED",
        call_count=5,
        events=(),
        report=ReportDraftOutput(
            markdown_content="# Laporan\n\nTemuan berbasis evidence.",
            source_evidence_refs=["paper-span-001"],
        ),
        signal=CompressedSignalOutput(
            data={
                "main_topic": "Persistence",
                "problem_addressed": "Lost output",
                "approach": "Private artifact store",
                "results": "Durable local output",
                "remaining_gap": None,
            },
            evidence_refs=["paper-span-001"],
            quality={"validation_status": "passed", "grounding_status": "passed"},
        ),
    )


def _failure_result(status: str = "FAILED") -> ReportGraphResult:
    return ReportGraphResult(
        status=status,
        call_count=1,
        events=(),
        failure_code="VALIDATION_ERROR",
        failure_reason="provider payload must never be persisted",
    )


def _ids():
    return uuid4(), uuid4(), uuid4(), uuid4()


def test_t10_resolves_safe_identity_from_private_metadata():
    identity = resolve_report_identity(_source())

    assert identity.arxiv_id == "2502.07071"
    assert identity.title == "A Private Paper: Safe Persistence"


def test_t10_success_persists_report_signal_status_and_completion_notification():
    store = InMemoryPrivateArtifactStore()
    writer = LocalReportOutcomeWriter(store)
    run_id, job_id, tenant_id, user_id = _ids()

    publication = writer.persist(
        result=_success_result(),
        source=_source(),
        run_id=run_id,
        job_id=job_id,
        tenant_id=tenant_id,
        user_id=user_id,
    )

    assert publication.status == "SUCCEEDED"
    assert publication.report_ref and publication.report_ref.startswith("private://")
    assert publication.signal_ref and publication.signal_ref.startswith("private://")
    assert publication.notification_ref and publication.notification_ref.startswith("private://")
    assert publication.notification_event == "report_complete"
    assert hashlib.sha256(store.read(publication.report_ref)).hexdigest() == publication.report_hash.removeprefix("sha256:")
    assert hashlib.sha256(store.read(publication.signal_ref)).hexdigest() == publication.signal_hash.removeprefix("sha256:")

    status = json.loads(store.read(publication.status_ref))
    notification = json.loads(store.read(publication.notification_ref))
    assert status["report_ref"] == publication.report_ref
    assert status["signal_ref"] == publication.signal_ref
    assert status["notification_event"] == "report_complete"
    assert notification["event_type"] == "report_complete"
    assert "provider payload must never be persisted" not in json.dumps(status)
    assert "provider payload must never be persisted" not in json.dumps(notification)


def test_t10_failure_persists_failed_status_without_success_artifacts():
    store = InMemoryPrivateArtifactStore()
    writer = LocalReportOutcomeWriter(store)
    run_id, job_id, tenant_id, user_id = _ids()

    publication = writer.persist(
        result=_failure_result(),
        source=_source(),
        run_id=run_id,
        job_id=job_id,
        tenant_id=tenant_id,
        user_id=user_id,
    )

    assert publication.status == "FAILED"
    assert publication.report_ref is None
    assert publication.signal_ref is None
    assert publication.notification_event == "report_failed"
    status = json.loads(store.read(publication.status_ref))
    assert status["report_ref"] is None
    assert status["signal_ref"] is None
    assert status["notification_event"] == "report_failed"


def test_t10_retryable_failure_does_not_emit_terminal_failure_notification():
    store = InMemoryPrivateArtifactStore()
    writer = LocalReportOutcomeWriter(store)
    run_id, job_id, tenant_id, user_id = _ids()

    publication = writer.persist(
        result=_failure_result("FAILED_RETRYABLE"),
        source=_source(),
        run_id=run_id,
        job_id=job_id,
        tenant_id=tenant_id,
        user_id=user_id,
    )

    assert publication.status == "FAILED_RETRYABLE"
    assert publication.notification_ref is None
    assert publication.notification_event is None


def test_t10_same_run_is_idempotent_and_reuses_terminal_manifest():
    store = InMemoryPrivateArtifactStore()
    writer = LocalReportOutcomeWriter(store)
    run_id, job_id, tenant_id, user_id = _ids()
    kwargs = {
        "result": _success_result(),
        "source": _source(),
        "run_id": run_id,
        "job_id": job_id,
        "tenant_id": tenant_id,
        "user_id": user_id,
    }

    first = writer.persist(**kwargs)
    second = writer.persist(**kwargs)

    assert second == first


class _FailSignalStore(InMemoryPrivateArtifactStore):
    def put_immutable(self, *, key, payload, content_type, metadata):
        if key.endswith("signal.json"):
            raise PrivateArtifactError("synthetic signal persistence failure")
        return super().put_immutable(
            key=key, payload=payload, content_type=content_type, metadata=metadata
        )


def test_t10_partial_write_never_publishes_success_status():
    store = _FailSignalStore()
    writer = LocalReportOutcomeWriter(store)
    run_id, job_id, tenant_id, user_id = _ids()

    with pytest.raises(PrivateArtifactError):
        writer.persist(
            result=_success_result(),
            source=_source(),
            run_id=run_id,
            job_id=job_id,
            tenant_id=tenant_id,
            user_id=user_id,
        )

    status_ref = f"private://s5a/t10/{job_id}/{run_id}/status.json"
    with pytest.raises(PrivateArtifactError):
        store.read(status_ref)


def test_t10_invalid_success_result_fails_closed_before_writes():
    store = InMemoryPrivateArtifactStore()
    writer = LocalReportOutcomeWriter(store)
    run_id, job_id, tenant_id, user_id = _ids()
    invalid = ReportGraphResult(status="SUCCEEDED", call_count=1, events=())

    with pytest.raises(LocalReportPersistenceError, match="requires report and signal"):
        writer.persist(
            result=invalid,
            source=_source(),
            run_id=run_id,
            job_id=job_id,
            tenant_id=tenant_id,
            user_id=user_id,
        )
