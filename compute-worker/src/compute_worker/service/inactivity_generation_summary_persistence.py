"""Persistensi notifikasi pemilihan dan ringkasan inactivity."""

from typing import Any

from compute_worker.domain.job import Job
from compute_worker.service.inactivity_generation_support import (
    InactivityGenerationStateError,
    _run_id_from_payload,
)
from compute_worker.repository.notification_writer import insert_notification


async def persist_inactivity_summary(pool: Any, job: Job) -> bool | None:
    """Menyimpan notifikasi ringkasan hanya setelah seluruh laporan terminal."""
    run_id = _run_id_from_payload(job.payload_ref)
    async with pool.acquire() as connection:
        async with connection.transaction():
            run = await connection.fetchrow(
                """SELECT status FROM inactivity_generation_runs
                   WHERE id=$1 AND tenant_id=$2 AND user_id=$3 FOR UPDATE""",
                run_id, job.tenant_id, job.user_id,
            )
            if run is None:
                raise InactivityGenerationStateError("summary run is outside job scope")
            if str(run["status"]) == "notified":
                return True
            states = await connection.fetch(
                """SELECT queue.status, item.paper_id, p.title FROM inactivity_generation_items item
                   JOIN job_queue queue ON queue.job_id=item.report_job_id
                   JOIN papers p ON p.id=item.paper_id
                   WHERE item.run_id=$1 AND item.selected=true
                   ORDER BY item.selection_rank ASC""",
                run_id,
            )
            if not states:
                return True
            if any(str(row["status"]) not in {"succeeded", "failed", "cancelled"} for row in states):
                return None
            succeeded = [row for row in states if str(row["status"]) == "succeeded"]
            if succeeded:
                await _notify_success(connection, job, succeeded)
            await connection.execute(
                """UPDATE inactivity_generation_runs SET status='notified',updated_at=now(),version=version+1
                   WHERE id=$1""",
                run_id,
            )
            return True


async def _notify_success(connection: Any, job: Job, succeeded: list[Any]) -> None:
    """Mengirim satu notifikasi setelah ringkasan sukses tersedia."""
    first_paper = succeeded[0]
    report = await connection.fetchrow(
        """SELECT id FROM reports WHERE paper_id=$1 AND tenant_id=$2 AND user_id=$3
           AND status='report_ready' ORDER BY created_at DESC LIMIT 1""",
        first_paper["paper_id"], job.tenant_id, job.user_id,
    )
    report_id = str(report["id"]) if report else None
    deep_link = f"/reports/{report_id}" if report_id else "/library?source=autonomous"
    raw_title = str(first_paper["title"] or "Paper").strip()
    paper_title = raw_title[:57] + "..." if len(raw_title) > 60 else raw_title
    if len(succeeded) == 1:
        title = f"Autonomous Summary: {paper_title}"
        body = f"Analysis report for '{paper_title}' is ready to read."
    else:
        title = f"{len(succeeded)} Autonomous Summaries Ready"
        body = f"Generated {len(succeeded)} reports starting with '{paper_title}'."
    await insert_notification(
        connection, tenant_id=job.tenant_id, user_id=job.user_id,
        event_type="autonomous_summary_ready", title=title, body=body,
        deep_link=deep_link, correlation_id=job.correlation_id,
    )


async def notify_inactivity_selection(connection, job, local_date, candidates, decisions) -> None:
    """Menerbitkan notifikasi pilihan otonom sebelum laporan selesai dalam transaksi pemilihan."""
    if any(decision.selected for decision in decisions):
        titles = [c.title for c in candidates if any(d.paper_id == c.paper_id and d.selected for d in decisions)]
        if len(titles) == 1:
            notif_title = "LLM memilih 1 paper untuk Anda"
            notif_body = f"'{titles[0][:70]}' dipilih secara otomatis dari daftar {local_date.isoformat()}."
        elif len(titles) <= 3:
            joined = ", ".join(f"'{t[:30]}'" for t in titles)
            notif_title = f"LLM memilih {len(titles)} paper untuk Anda"
            notif_body = f"{joined} dipilih dari daftar {local_date.isoformat()}."
        else:
            first = titles[0][:50]
            notif_title = f"LLM memilih {len(titles)} paper untuk Anda"
            notif_body = f"Termasuk '{first}' dan {len(titles) - 1} paper lainnya dari daftar {local_date.isoformat()}."
        await insert_notification(
            connection, tenant_id=job.tenant_id, user_id=job.user_id,
            event_type="inactivity_papers_selected", title=notif_title,
            body=notif_body, deep_link=f"/daily-lists/{local_date.isoformat()}",
            correlation_id=job.correlation_id,
        )
