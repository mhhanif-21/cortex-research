"""Transisi status paper yang dipicu oleh klaim job report di worker."""

from __future__ import annotations

from datetime import datetime

from compute_worker.domain.report_keys import report_paper_id


async def mark_report_paper_processing(conn, row, now: datetime) -> None:
    """Menaikkan status paper ke processing ketika job report diklaim.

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
