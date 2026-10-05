"""Transisi status paper yang dipicu oleh klaim job report v2 di worker."""

from __future__ import annotations

import uuid
from datetime import datetime

REPORT_BUSINESS_KEY_PREFIX = "report:html_single_paper_v2:"


def report_paper_id(business_key: object) -> uuid.UUID | None:
    """Mengekstrak paper id dari business key report v2, atau None bila tidak cocok."""
    if business_key is None:
        return None
    value = str(business_key)
    if not value.startswith(REPORT_BUSINESS_KEY_PREFIX):
        return None
    try:
        return uuid.UUID(value.rsplit(":", 1)[-1])
    except ValueError:
        return None


async def mark_report_paper_processing(conn, row, now: datetime) -> None:
    """Menaikkan status paper ke processing ketika job report v2 diklaim.

    SM-002 menetapkan transisi accepted/report_failed ke processing terjadi saat
    job report diklaim, sehingga loader sumber selalu melihat status processing.
    """
    if str(row["job_type"]) != "report_generation_v2":
        return
    paper_id = report_paper_id(row["business_key"])
    if paper_id is None:
        return
    await conn.execute(
        """
        UPDATE papers
        SET status = 'processing', updated_at = $2, version = version + 1
        WHERE id = $1 AND tenant_id = $3 AND user_id = $4
          AND status IN ('accepted', 'report_failed')
        """,
        paper_id,
        now,
        row["tenant_id"],
        row["user_id"],
    )
