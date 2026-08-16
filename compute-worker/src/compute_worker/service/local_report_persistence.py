"""Docker-local publication boundary for S5A-T10.

The graph keeps provider output in memory.  This module publishes only the
validated, user-facing report and signal plus a redacted status/notification
manifest into the private Docker volume.  A status manifest is the final
publication pointer; report and signal artifacts may be orphaned after a
failed write, but they are never advertised as a successful outcome.
"""

from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from uuid import UUID

from compute_worker.domain.private_artifact import (
    PrivateArtifactError,
    PrivateArtifactRecord,
    PrivateArtifactStore,
)
from compute_worker.domain.report_notification import (
    REPORT_COMPLETE_EVENT,
    REPORT_FAILED_EVENT,
    ReportNotificationDetails,
    ReportNotificationFactory,
)
from compute_worker.service.report_source_resolver import ReportSourceBundle
from compute_worker.service.report_state_graph import ReportGraphResult


class LocalReportPersistenceError(RuntimeError):
    """Raised when a local report outcome cannot be published safely."""


@dataclass(frozen=True)
class ReportIdentity:
    arxiv_id: str
    title: str


@dataclass(frozen=True)
class LocalReportPublication:
    """Opaque references for one immutable local report outcome."""

    status: str
    job_id: UUID
    run_id: UUID
    status_ref: str
    notification_ref: Optional[str] = None
    notification_id: Optional[UUID] = None
    notification_event: Optional[str] = None
    report_ref: Optional[str] = None
    report_hash: Optional[str] = None
    signal_ref: Optional[str] = None
    signal_hash: Optional[str] = None
    failure_code: Optional[str] = None


_ARXIV_ID = re.compile(r"(?P<id>\d{4}\.\d{4,5})v\d+$")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def resolve_report_identity(source: ReportSourceBundle) -> ReportIdentity:
    """Extract safe Arxiv identity from the private source bundle only."""

    match = _ARXIV_ID.search(source.source_id)
    if match is None:
        raise LocalReportPersistenceError("private source identity is invalid")

    try:
        root = ET.fromstring(source.metadata_text)
    except ET.ParseError as exc:
        raise LocalReportPersistenceError("private source metadata is not valid XML") from exc

    title = ""
    for entry in root.iter():
        if _local_name(entry.tag) != "entry":
            continue
        for child in entry:
            if _local_name(child.tag) == "title" and child.text:
                title = child.text
                break
        if title:
            break
    title = _safe_title(title)
    if not title:
        raise LocalReportPersistenceError("private source title is unavailable")
    return ReportIdentity(arxiv_id=match.group("id"), title=title)


class LocalReportOutcomeWriter:
    """Publish S5A report outcomes into the private artifact store."""

    def __init__(
        self,
        artifact_store: PrivateArtifactStore,
        *,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._artifact_store = artifact_store
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def persist(
        self,
        *,
        result: ReportGraphResult,
        source: ReportSourceBundle,
        run_id: UUID,
        job_id: UUID,
        tenant_id: UUID,
        user_id: UUID,
        correlation_id: Optional[UUID] = None,
    ) -> LocalReportPublication:
        """Persist one graph outcome; the status manifest is published last."""

        status_ref = self._status_ref(job_id, run_id)
        existing = self._read_existing_publication(status_ref)
        if existing is not None:
            return existing

        identity = resolve_report_identity(source)
        details = ReportNotificationDetails(
            tenant_id=tenant_id,
            user_id=user_id,
            job_id=job_id,
            arxiv_id=identity.arxiv_id,
            title=identity.title,
            correlation_id=correlation_id or job_id,
        )

        if result.status == "SUCCEEDED":
            if result.report is None or result.signal is None:
                raise LocalReportPersistenceError(
                    "successful graph result requires report and signal"
                )
            publication = self._persist_success(
                result=result,
                source=source,
                run_id=run_id,
                job_id=job_id,
                details=details,
                status_ref=status_ref,
            )
        else:
            publication = self._persist_failure(
                result=result,
                source=source,
                run_id=run_id,
                job_id=job_id,
                details=details,
                status_ref=status_ref,
            )

        status_payload = self._status_payload(publication, source)
        self._put_json(
            key=self._status_key(job_id, run_id),
            payload=status_payload,
            content_type="application/json",
            metadata={
                "artifact_kind": "s5a_t10_outcome_status",
                "job_id": str(job_id),
                "run_id": str(run_id),
                "outcome_status": publication.status,
            },
            allow_existing=True,
        )
        return publication

    def _persist_success(
        self,
        *,
        result: ReportGraphResult,
        source: ReportSourceBundle,
        run_id: UUID,
        job_id: UUID,
        details: ReportNotificationDetails,
        status_ref: str,
    ) -> LocalReportPublication:
        report_payload = result.report.markdown_content.encode("utf-8")  # type: ignore[union-attr]
        signal_payload = _canonical_json(result.signal.model_dump(mode="json"))  # type: ignore[union-attr]
        report = self._put(
            key=self._artifact_key(job_id, run_id, "report.md"),
            payload=report_payload,
            content_type="text/markdown; charset=utf-8",
            metadata={
                "artifact_kind": "s5a_t10_report",
                "job_id": str(job_id),
                "run_id": str(run_id),
                "source_hash": source.source_hash,
            },
        )
        signal = self._put(
            key=self._artifact_key(job_id, run_id, "signal.json"),
            payload=signal_payload,
            content_type="application/json",
            metadata={
                "artifact_kind": "s5a_t10_signal",
                "job_id": str(job_id),
                "run_id": str(run_id),
                "source_hash": source.source_hash,
            },
        )
        notification = ReportNotificationFactory.complete(details)
        notification_record = self._put_notification(
            key=self._artifact_key(job_id, run_id, "notification.json"),
            notification=notification,
        )
        return LocalReportPublication(
            status="SUCCEEDED",
            job_id=job_id,
            run_id=run_id,
            status_ref=status_ref,
            notification_ref=notification_record.ref,
            notification_id=notification.id,
            notification_event=REPORT_COMPLETE_EVENT,
            report_ref=report.ref,
            report_hash=report.content_hash,
            signal_ref=signal.ref,
            signal_hash=signal.content_hash,
        )

    def _persist_failure(
        self,
        *,
        result: ReportGraphResult,
        source: ReportSourceBundle,
        run_id: UUID,
        job_id: UUID,
        details: ReportNotificationDetails,
        status_ref: str,
    ) -> LocalReportPublication:
        notification_ref = None
        notification_id = None
        notification_event = None
        if result.status == "FAILED":
            notification = ReportNotificationFactory.failed(details)
            notification_record = self._put_notification(
                key=self._artifact_key(job_id, run_id, "notification.json"),
                notification=notification,
            )
            notification_ref = notification_record.ref
            notification_id = notification.id
            notification_event = REPORT_FAILED_EVENT
        return LocalReportPublication(
            status=result.status,
            job_id=job_id,
            run_id=run_id,
            status_ref=status_ref,
            notification_ref=notification_ref,
            notification_id=notification_id,
            notification_event=notification_event,
            failure_code=result.failure_code,
        )

    def _put_notification(self, *, key: str, notification: Any) -> PrivateArtifactRecord:
        payload = _canonical_json(notification.model_dump(mode="json"))
        return self._put_json(
            key=key,
            payload=payload,
            content_type="application/json",
            metadata={"artifact_kind": "s5a_t10_notification"},
            allow_existing=True,
            notification_identity=notification,
        )

    def _put_json(
        self,
        *,
        key: str,
        payload: bytes,
        content_type: str,
        metadata: dict[str, str],
        allow_existing: bool = False,
        notification_identity: Any = None,
    ) -> PrivateArtifactRecord:
        return self._put(
            key=key,
            payload=payload,
            content_type=content_type,
            metadata=metadata,
            allow_existing=allow_existing,
            notification_identity=notification_identity,
        )

    def _put(
        self,
        *,
        key: str,
        payload: bytes,
        content_type: str,
        metadata: dict[str, str],
        allow_existing: bool = False,
        notification_identity: Any = None,
    ) -> PrivateArtifactRecord:
        ref = f"private://{key}"
        try:
            existing = self._artifact_store.read(ref)
        except PrivateArtifactError:
            return self._artifact_store.put_immutable(
                key=key,
                payload=payload,
                content_type=content_type,
                metadata=metadata,
            )

        existing_hash = _sha256_bytes(existing)
        expected_hash = _sha256_bytes(payload)
        if existing_hash != expected_hash:
            if not allow_existing or notification_identity is None:
                raise LocalReportPersistenceError("immutable local artifact content mismatch")
            try:
                existing_notification = json.loads(existing.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise LocalReportPersistenceError("existing notification artifact is invalid") from exc
            expected_notification = notification_identity.model_dump(mode="json")
            for field in ("id", "tenant_id", "user_id", "event_type", "title", "body", "deep_link", "correlation_id"):
                if existing_notification.get(field) != expected_notification.get(field):
                    raise LocalReportPersistenceError("immutable notification identity mismatch")
            existing_hash = _sha256_bytes(existing)
        return PrivateArtifactRecord(
            ref=ref,
            content_hash=existing_hash,
            content_length=len(existing),
            content_type=content_type,
            created_at=self._clock(),
        )

    def _read_existing_publication(self, status_ref: str) -> Optional[LocalReportPublication]:
        try:
            payload = self._artifact_store.read(status_ref)
        except PrivateArtifactError:
            return None
        try:
            data = json.loads(payload.decode("utf-8"))
            return LocalReportPublication(
                status=str(data["status"]),
                job_id=UUID(str(data["job_id"])),
                run_id=UUID(str(data["run_id"])),
                status_ref=status_ref,
                notification_ref=data.get("notification_ref"),
                notification_id=UUID(str(data["notification_id"])) if data.get("notification_id") else None,
                notification_event=data.get("notification_event"),
                report_ref=data.get("report_ref"),
                report_hash=data.get("report_hash"),
                signal_ref=data.get("signal_ref"),
                signal_hash=data.get("signal_hash"),
                failure_code=data.get("failure_code"),
            )
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, ValueError, TypeError) as exc:
            raise LocalReportPersistenceError("existing local status artifact is invalid") from exc

    @staticmethod
    def _status_payload(publication: LocalReportPublication, source: ReportSourceBundle) -> bytes:
        return _canonical_json(
            {
                "schema_id": "s5a-t10-local-report-outcome",
                "schema_version": "1.0",
                "status": publication.status,
                "job_id": str(publication.job_id),
                "run_id": str(publication.run_id),
                "source_ref": source.source_ref,
                "source_hash": source.source_hash,
                "report_ref": publication.report_ref,
                "report_hash": publication.report_hash,
                "signal_ref": publication.signal_ref,
                "signal_hash": publication.signal_hash,
                "notification_ref": publication.notification_ref,
                "notification_id": str(publication.notification_id) if publication.notification_id else None,
                "notification_event": publication.notification_event,
                "failure_code": publication.failure_code,
            }
        )

    @staticmethod
    def _artifact_key(job_id: UUID, run_id: UUID, name: str) -> str:
        return f"s5a/t10/{job_id}/{run_id}/{name}"

    @classmethod
    def _status_key(cls, job_id: UUID, run_id: UUID) -> str:
        return cls._artifact_key(job_id, run_id, "status.json")

    @classmethod
    def _status_ref(cls, job_id: UUID, run_id: UUID) -> str:
        return f"private://{cls._status_key(job_id, run_id)}"


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return f"sha256:{hashlib.sha256(value).hexdigest()}"


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _safe_title(value: str) -> str:
    return _CONTROL.sub(" ", " ".join(value.split()))[:500].strip()


__all__ = [
    "LocalReportOutcomeWriter",
    "LocalReportPersistenceError",
    "LocalReportPublication",
    "ReportIdentity",
    "resolve_report_identity",
]
