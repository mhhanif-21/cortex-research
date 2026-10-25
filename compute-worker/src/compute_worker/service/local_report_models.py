"""Model identitas dan publish hasil laporan lokal Docker."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from compute_worker.service.report_source_resolver import ReportSourceBundle


class LocalReportPersistenceError(RuntimeError):
    """Raised when a local report outcome cannot be published safely."""


@dataclass(frozen=True)
class ReportIdentity:
    """Identitas aman laporan lokal yang berasal dari sumber privat."""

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


def _local_name(tag: str) -> str:
    """Memvalidasi nama artefak lokal agar tidak keluar dari direktori publikasi privat."""
    return tag.rsplit("}", 1)[-1]


def _safe_title(value: str) -> str:
    """Menormalisasi judul laporan lokal dan menolak nilai kosong atau tidak valid."""
    return _CONTROL.sub(" ", " ".join(value.split()))[:500].strip()
