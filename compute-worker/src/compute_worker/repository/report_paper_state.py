"""Transisi status paper yang dipicu oleh klaim job report di worker."""

from __future__ import annotations

from datetime import datetime

from compute_worker.domain.report_keys import report_paper_id
from persistence.report_admission import REPORT_JOB_TYPES


async def mark_report_paper_processing(conn, row, now: datetime) -> None:
    """Menaikkan status paper ke processing ketika job report diklaim."""
    if str(row["job_type"]) not in {"report_generation_v2", "custom_format_report"}:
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


async def mark_report_paper_failed(conn, row, now: datetime) -> None:
    """Menandai kegagalan paper pada completion maupun reclaim terminal yang sama-sama atomik."""
    if str(row["job_type"]) not in REPORT_JOB_TYPES:
        return
    paper_id = report_paper_id(row["business_key"])
    if paper_id is None:
        return
    await conn.execute(
        """UPDATE papers SET status='report_failed',updated_at=$2,version=version+1
           WHERE id=$1 AND tenant_id=$3 AND user_id=$4 AND status='processing'""",
        paper_id, now, row["tenant_id"], row["user_id"],
    )
