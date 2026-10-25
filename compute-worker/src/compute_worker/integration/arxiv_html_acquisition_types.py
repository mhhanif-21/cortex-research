"""Tipe kontrak bersama untuk akuisisi HTML full-text ArXiv."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Literal


SourceMode = Literal["native_arxiv_html", "ar5iv_html"]

_NATIVE_HOSTS = frozenset({"arxiv.org", "www.arxiv.org"})
_AR5IV_HOSTS = frozenset({"ar5iv.labs.arxiv.org"})
_HTML_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml"})
_IDENTIFIER_PATTERN = re.compile(
    r"^(?P<paper_id>(?:\d{4}\.\d{4,5}|[a-z][a-z.-]+(?:\.[a-z]{2})?/\d{7}))"
    r"(?P<revision>v[1-9]\d*)?$",
    re.IGNORECASE,
)
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


@dataclass(frozen=True)
class HtmlAcquisitionAttempt:
    """Data diagnostik aman untuk satu upaya akuisisi Native/ar5iv."""

    source_mode: SourceMode
    requested_url: str
    failure_kind: str
    http_status: int | None = None


@dataclass(frozen=True)
class AcquiredHtmlSource:
    """HTML full-text tervalidasi yang siap dinormalisasi lebih lanjut."""

    paper_identifier: str
    source_mode: SourceMode
    requested_url: str
    final_url: str
    html: str
    content_type: str
    content_hash: str
    fetched_at: datetime


class FullTextHtmlUnavailableError(RuntimeError):
    """Tidak ada sumber HTML yang diizinkan menghasilkan paper full-text valid."""

    code = "FULL_TEXT_HTML_UNAVAILABLE"
    llm_requests_used = 0

    def __init__(self, attempts: tuple[HtmlAcquisitionAttempt, ...]) -> None:
        """Menetapkan pesan dan metadata kegagalan FullTextHtmlUnavailableError dari parameter konstruktor."""
        self.attempts = attempts
        failure_summary = ", ".join(
            f"{attempt.source_mode}:{attempt.failure_kind}" for attempt in attempts
        )
        super().__init__(f"{self.code}: {failure_summary}")


class _SourceAcquisitionFailure(RuntimeError):
    """Kegagalan internal yang dapat dicatat sebagai satu hasil upaya sumber."""

    def __init__(
        self,
        failure_kind: str,
        *,
        http_status: int | None = None,
    ) -> None:
        """Menetapkan pesan dan metadata kegagalan _SourceAcquisitionFailure dari parameter konstruktor."""
        self.failure_kind = failure_kind
        self.http_status = http_status
        super().__init__(failure_kind)
