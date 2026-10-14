"""Repositori PostgreSQL untuk status dan item generasi inactivity."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Mapping, Sequence
from uuid import UUID, uuid4

from compute_worker.domain.inactivity_generation import (
    InactivityCandidate,
    InactivityRunResult,
    InactivitySelectionOutput,
)
from compute_worker.domain.job import Job
from compute_worker.repository.job_enqueue import enqueue_job
from compute_worker.repository.notification_writer import insert_notification
from compute_worker.service.inactivity_report_jobs import (
    enqueue_report_job,
    resolve_default_pipeline_version,
)
from compute_worker.service.inactivity_generation_support import (
    DEFAULT_RESEARCH_GOAL,
    DEFAULT_RUN_STALE_AFTER,
    FINAL_RUN_STATUSES,
    RUNNING,
    InactivityGenerationStateError,
    _json_mapping,
    _local_day_bounds,
    _validated_decisions,
    _validated_quota,
)
from compute_worker.service.inactivity_generation_summary_persistence import persist_inactivity_summary


class AsyncpgInactivityRepository:
    """Tenant-scoped PostgreSQL state. No app-open or last-seen field is read."""

    def __init__(self, pool: Any, stale_after: timedelta | None = None) -> None:
        self._pool = pool
        self._stale_after = stale_after if stale_after is not None else DEFAULT_RUN_STALE_AFTER

    async def selection_deadline(self, job: Job, local_date: date) -> datetime | None:
        """Membaca deadline persisten daftar yang akan diproses otomatis."""
        return await self._pool.fetchval(
            """SELECT COALESCE(expires_at, available_at + interval '24 hours')
               FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3""",
            job.tenant_id, job.user_id, local_date,
        )

    async def defer_selection(self, job: Job, local_date: date, deadline: datetime) -> None:
        """Menjadwalkan ulang job terlambat konfigurasi tanpa klaim run terminal."""
        async with self._pool.acquire() as connection:
            await enqueue_job(
                connection, tenant_id=job.tenant_id, user_id=job.user_id,
                job_type="inactivity_autonomous_generation",
                business_key=job.business_key or f"inactivity_autonomous_generation:{local_date + timedelta(days=1)}",
                idempotency_key=f"deadline:{local_date.isoformat()}",
                payload_ref=job.payload_ref or f"postgres://inactivity_autonomous_generation/{local_date + timedelta(days=1)}",
                next_attempt_at=deadline, correlation_id=job.correlation_id, conflict="reschedule",
            )

    async def begin(self, job: Job, local_date: date) -> tuple[UUID, str, bool]:
        """Ambil-alih run yang belum final; run basi pemilik gagal boleh diambil instance lain."""
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                run_id = uuid4()
                inserted = await connection.fetchrow(
                    """INSERT INTO inactivity_generation_runs(
                           id,tenant_id,user_id,local_date,status,correlation_id
                       ) VALUES($1,$2,$3,$4,$5,$6)
                       ON CONFLICT(tenant_id,user_id,local_date) DO NOTHING
                       RETURNING id,status""",
                    run_id, job.tenant_id, job.user_id, local_date, RUNNING, job.correlation_id,
                )
                if inserted is not None:
                    return UUID(str(inserted["id"])), str(inserted["status"]), True
                row = await connection.fetchrow(
                    """SELECT id,status FROM inactivity_generation_runs
                       WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3 FOR UPDATE""",
                    job.tenant_id, job.user_id, local_date,
                )
                if row is None:
                    raise InactivityGenerationStateError("inactivity run was not persisted")
                current_id = UUID(str(row["id"]))
                if str(row["status"]) != RUNNING:
                    return current_id, str(row["status"]), False
                # Run kosong yang usang menandakan pemiliknya gagal di tengah jalan.
                takeover = await connection.fetchrow(
                    """UPDATE inactivity_generation_runs
                       SET correlation_id=$2, updated_at=now(), version=version+1
                       WHERE id=$1 AND status=$3 AND updated_at < now() - $4::interval
                       RETURNING id""",
                    current_id, job.correlation_id, RUNNING, self._stale_after,
                )
                return current_id, RUNNING, takeover is not None

    async def load_context(
        self, job: Job, local_date: date
    ) -> tuple[str, list[Mapping[str, Any]], list[InactivityCandidate], int, int]:
        """Memuat konteks goal, sinyal, dan kandidat untuk generasi inactivity."""
        day_start, day_end = _local_day_bounds(local_date)
        goal = await self._pool.fetchval(
            """SELECT goal_text FROM research_goals
               WHERE tenant_id=$1 AND user_id=$2 AND effective_to IS NULL
               ORDER BY effective_from DESC,id DESC LIMIT 1""",
            job.tenant_id, job.user_id,
        )
        if not goal or not str(goal).strip():
            goal = DEFAULT_RESEARCH_GOAL
        quota = await self._pool.fetchrow(
            """SELECT plan.generation_config AS plan_config,
                      settings.generation_config AS settings_config
               FROM user_settings settings
               LEFT JOIN LATERAL (
                   SELECT generation_config FROM topic_plans
                   WHERE tenant_id=$1 AND user_id=$2 AND start_date <= $3 AND end_date >= $3
                   ORDER BY start_date DESC,id DESC LIMIT 1
               ) plan ON true
               WHERE settings.tenant_id=$1 AND settings.user_id=$2""",
            job.tenant_id, job.user_id, local_date,
        )
        config = (quota["plan_config"] if quota and quota["plan_config"] is not None
                  else quota["settings_config"] if quota else None)
        minimum, maximum = _validated_quota(config)
        rows = await self._pool.fetch(
            """SELECT paper.id,paper.title,paper.abstract_en,item.rank
               FROM daily_lists list
               JOIN daily_list_items item
                 ON item.daily_list_id=list.id AND item.tenant_id=list.tenant_id AND item.user_id=list.user_id
               JOIN papers paper
                 ON paper.id=item.paper_id AND paper.tenant_id=list.tenant_id AND paper.user_id=list.user_id
               WHERE list.tenant_id=$1 AND list.user_id=$2 AND list.local_date=$3
                 AND item.triage_state='offered' AND paper.status='offered'
                 AND NOT EXISTS (
                   SELECT 1 FROM triage_decisions decision
                   WHERE decision.tenant_id=list.tenant_id AND decision.user_id=list.user_id
                     AND decision.paper_id=paper.id
                 )
               ORDER BY item.rank,item.id""",
            job.tenant_id, job.user_id, local_date,
        )
        if not rows:
            # Cold-start fallback: if yesterday's list is empty (e.g. fresh install/reinstall),
            # gather untriaged papers offered or discovered for this user.
            rows = await self._pool.fetch(
                """SELECT paper.id, paper.title, paper.abstract_en, 1 AS rank
                   FROM papers paper
                   WHERE paper.tenant_id=$1 AND paper.user_id=$2
                     AND paper.status IN ('offered', 'discovered', 'pending_triage')
                     AND NOT EXISTS (
                       SELECT 1 FROM triage_decisions decision
                       WHERE decision.tenant_id=paper.tenant_id AND decision.user_id=paper.user_id
                         AND decision.paper_id=paper.id
                     )
                     AND NOT EXISTS (
                       SELECT 1 FROM exclusions e
                       WHERE e.tenant_id=paper.tenant_id AND e.user_id=paper.user_id
                         AND e.paper_id=paper.id
                     )
                   ORDER BY paper.created_at DESC
                   LIMIT 10""",
                job.tenant_id, job.user_id,
            )
        signal_rows = await self._pool.fetch(
            """SELECT payload FROM compressed_signals
               WHERE tenant_id=$1 AND user_id=$2 AND created_at >= $3 AND created_at < $4
               ORDER BY created_at,id""",
            job.tenant_id, job.user_id, day_start - timedelta(days=14), day_end,
        )
        signals = [_json_mapping(row["payload"], "compressed signal") for row in signal_rows]
        return (
            str(goal), signals,
            [
                InactivityCandidate(
                    paper_id=row["id"],
                    paper_revision_id=str(row["id"]),
                    title=row["title"],
                    abstract_en=row["abstract_en"],
                    offered_rank=row["rank"],
                )
                for row in rows
            ],
            minimum, maximum,
        )

    async def mark_empty(self, run_id: UUID, job: Job) -> None:
        """Menandai run inactivity selesai dengan status kosong."""
        await self._pool.execute(
            """UPDATE inactivity_generation_runs SET status='empty',updated_at=now(),version=version+1
               WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND status=$4""",
            run_id, job.tenant_id, job.user_id, RUNNING,
        )

    async def abandon(self, run_id: UUID, job: Job) -> None:
        """Allow the queue-owned retry after a failed provider call; never erase final state."""
        await self._pool.execute(
            """DELETE FROM inactivity_generation_runs
               WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND status=$4""",
            run_id, job.tenant_id, job.user_id, RUNNING,
        )

    async def publish(
        self,
        *,
        run_id: UUID,
        job: Job,
        local_date: date,
        candidates: Sequence[InactivityCandidate],
        output: InactivitySelectionOutput,
        minimum: int,
        maximum: int,
        final_selector_candidate_ids: frozenset[UUID] | None = None,
        personalization_model_version: str | None = None,
    ) -> InactivityRunResult:
        """Menerbitkan hasil pemilihan inactivity ke pustaka pengguna."""
        decisions = _validated_decisions(candidates, output, minimum, maximum)
        selected = [item for item in decisions if item.selected]
        decided_at = datetime.now(timezone.utc)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                run = await connection.fetchrow(
                    """SELECT status FROM inactivity_generation_runs
                       WHERE id=$1 AND tenant_id=$2 AND user_id=$3 FOR UPDATE""",
                    run_id, job.tenant_id, job.user_id,
                )
                if run is None:
                    raise InactivityGenerationStateError("inactivity run is outside job scope")
                if str(run["status"]) in FINAL_RUN_STATUSES:
                    count = await connection.fetchval(
                        "SELECT count(*) FROM inactivity_generation_items WHERE run_id=$1 AND selected=true", run_id
                    )
                    return InactivityRunResult(local_date=local_date, selected_count=int(count or 0), already_completed=True)
                if str(run["status"]) != RUNNING:
                    raise InactivityGenerationStateError("inactivity run has an unknown state")
                daily_list = await connection.fetchrow(
                    """SELECT id, expires_at, available_at, finalized_at, finalized_by
                       FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3
                       FOR UPDATE""",
                    job.tenant_id, job.user_id, local_date,
                )
                if daily_list is None:
                    raise InactivityGenerationStateError("automatic selection requires a persisted daily list")
                if daily_list["finalized_at"] is not None:
                    raise InactivityGenerationStateError("daily list was finalized before automatic publication")
                deadline = daily_list["expires_at"]
                if deadline is None and daily_list["available_at"] is not None:
                    deadline = daily_list["available_at"] + timedelta(hours=24)
                if deadline is None or deadline > decided_at:
                    raise InactivityGenerationStateError("daily list selection deadline has not expired")
                default_pipeline_version = await resolve_default_pipeline_version(connection, job)
                selected_rank = 0
                for decision in decisions:
                    report_job_id = uuid4() if decision.selected else None
                    if decision.selected:
                        selected_rank += 1
                    route = (
                        "inactivity.final_selection"
                        if final_selector_candidate_ids is None or decision.paper_id in final_selector_candidate_ids
                        else "personalization_model"
                    )
                    metadata: dict[str, object] = {"route": route, "local_date": local_date.isoformat()}
                    if personalization_model_version is not None:
                        metadata["personalization_model_version"] = personalization_model_version
                    await connection.execute(
                        """INSERT INTO inactivity_generation_items(
                               id,run_id,tenant_id,user_id,paper_id,selected,selection_rank,rationale,report_job_id
                           ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)""",
                        uuid4(), run_id, job.tenant_id, job.user_id, decision.paper_id,
                        decision.selected, selected_rank if decision.selected else None, decision.rationale, report_job_id,
                    )
                    decision_value = "selected" if decision.selected else "skipped"
                    await connection.execute(
                        """UPDATE papers SET decision=$1, decision_actor='llm', decided_at=$2,
                                  updated_at=$2, version=version+1
                           WHERE id=$3 AND tenant_id=$4 AND user_id=$5""",
                        decision_value, decided_at, decision.paper_id, job.tenant_id, job.user_id,
                    )
                    await connection.execute(
                        """UPDATE daily_list_items SET decision=$1, decision_actor='llm', decided_at=$2,
                                  triage_state=$1, updated_at=$2
                           WHERE daily_list_id=$3 AND tenant_id=$4 AND user_id=$5 AND paper_id=$6""",
                        decision_value, decided_at, daily_list["id"], job.tenant_id,
                        job.user_id, decision.paper_id,
                    )
                    event_type = "inactivity_selected" if decision.selected else "inactivity_returned"
                    await connection.execute(
                        """INSERT INTO audit_log(id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id)
                           VALUES($1,$2,$3,$4,'paper',$5,$6,$7::jsonb,$8)""",
                        uuid4(), job.tenant_id, job.user_id, event_type, str(decision.paper_id), decision.rationale,
                        json.dumps(metadata), job.correlation_id,
                    )
                    if decision.selected:
                        updated = await connection.execute(
                            """UPDATE papers SET status='processing',updated_at=now(),version=version+1
                               WHERE id=$1 AND tenant_id=$2 AND user_id=$3 AND status IN ('offered', 'discovered', 'pending_triage')""",
                            decision.paper_id, job.tenant_id, job.user_id,
                        )
                        if updated.endswith("0"):
                            raise InactivityGenerationStateError("selected paper is no longer eligible")
                        await enqueue_report_job(connection, job, job_id=report_job_id,
                            paper_id=decision.paper_id, pipeline_version=default_pipeline_version, run_id=run_id)
                await enqueue_job(
                    connection,
                    tenant_id=job.tenant_id,
                    user_id=job.user_id,
                    job_type="inactivity_summary",
                    business_key=f"inactivity-summary:{run_id}",
                    payload_ref=f"postgres://inactivity-generation/{run_id}",
                    priority=-100,
                    correlation_id=job.correlation_id,
                    conflict="nothing",
                )
                # Notify user immediately so they know which papers the LLM selected
                # before the full report is generated (Bug #4 transparency fix).
                if selected:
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
                await connection.execute(
                    """UPDATE daily_lists SET finalized_at=$1, finalized_by='llm', updated_at=$1
                       WHERE id=$2 AND tenant_id=$3 AND user_id=$4 AND finalized_at IS NULL""",
                    decided_at, daily_list["id"], job.tenant_id, job.user_id,
                )
                await connection.execute(
                    """UPDATE inactivity_generation_runs SET status='selected',updated_at=now(),version=version+1
                       WHERE id=$1""", run_id,
                )
        return InactivityRunResult(local_date=local_date, selected_count=len(selected))

    async def persist_summary(self, job: Job) -> bool | None:
        """Menyimpan ringkasan inactivity yang telah selesai diproses."""
        return await persist_inactivity_summary(self._pool, job)
