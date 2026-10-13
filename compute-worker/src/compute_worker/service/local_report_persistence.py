"""Docker-local publication boundary for.

The graph keeps provider output in memory. This module publishes only the
validated, user-facing report and signal plus a redacted status/notification
manifest into the private Docker volume. A status manifest is the final
publication pointer; report and signal artifacts may be orphaned after a
failed write, but they are never advertised as a successful outcome.
"""

from __future__ import annotations

from compute_worker.service.local_report_models import (
    LocalReportPersistenceError,
    LocalReportPublication,
    ReportIdentity,
    resolve_report_identity,
)
from compute_worker.service.local_report_writer import (
    LocalReportOutcomeWriter,
)

__all__ = [
    "LocalReportOutcomeWriter",
    "LocalReportPersistenceError",
    "LocalReportPublication",
    "ReportIdentity",
    "resolve_report_identity",
]
