"""Repositori PostgreSQL untuk status dan item generasi inactivity."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any, Mapping, Sequence
from uuid import UUID, uuid4

from compute_worker.domain.inactivity_generation import (
    InactivityCandidate,
    InactivityRunResult,
    InactivitySelectionOutput,
)
from compute_worker.domain.job import Job
from compute_worker.service.inactivity_generation_support import (
    DEFAULT_RESEARCH_GOAL,
    FINAL_RUN_STATUSES,
    RUNNING,
    InactivityGenerationStateError,
    _json_mapping,
    _local_day_bounds,
    _run_id_from_payload,
    _validated_decisions,
    _validated_quota,
)


class AsyncpgInactivityRepository:
    """Tenant-scoped PostgreSQL state. No app-open or last-seen field is read."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def triage_count(self, job: Job, local_date: date) -> int:
        start, end = _local_day_bounds(local_date)
        value = await self._pool.fetchval(
            """SELECT count(*) FROM triage_decisions
               WHERE tenant_id=$1 AND user_id=$2
                 AND created_at >= $3 AND created_at < $4
                 AND action IN ('accept','reject','defer')""",
            job.tenant_id, job.user_id, start, end,
        )
        return int(value or 0)

    async def ensure_skipped(self, job: Job, local_date: date) -> InactivityRunResult:
        async with self._pool.acquire() as connection:
            await connection.execute(
                """INSERT INTO inactivity_generation_runs(
                       id,tenant_id,user_id,local_date,status,correlation_id
                   ) VALUES($1,$2,$3,$4,'skipped',$5)
                   ON CONFLICT(tenant_id,user_id,local_date) DO NOTHING""",
                uuid4(), job.tenant_id, job.user_id, local_date, job.correlation_id,
            )
        return InactivityRunResult(local_date=local_date, selected_count=0)

    async def begin(self, job: Job, local_date: date) -> tuple[UUID, str, bool]:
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
                return UUID(str(row["id"])), str(row["status"]), False

    async def load_context(
        self, job: Job, local_date: date
    ) -> tuple[str, list[Mapping[str, Any]], list[InactivityCandidate], int, int]:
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
        decisions = _validated_decisions(candidates, output, minimum, maximum)
        selected = [item for item in decisions if item.selected]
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
                        await connection.execute(
                            """INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,
                                                      payload_ref,contract_version,status,priority,correlation_id)
                               VALUES($1,$2,$3,'report_generation_v2',$4,$5,$6,'core.v1','queued',10,$7)
                               ON CONFLICT(user_id,job_type,business_key,idempotency_key) DO NOTHING""",
                            report_job_id, job.tenant_id, job.user_id,
                            f"report:html_single_paper_v2:{decision.paper_id}", f"inactivity:{run_id}",
                            f"postgres://inactivity-generation/{run_id}", job.correlation_id,
                        )
                await connection.execute(
                    """INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,idempotency_key,
                                                  payload_ref,contract_version,status,priority,correlation_id)
                       VALUES($1,$2,$3,'inactivity_summary',$4,'v1',$5,'core.v1','queued',-100,$6)
                       ON CONFLICT(user_id,job_type,business_key,idempotency_key) DO NOTHING""",
                    uuid4(), job.tenant_id, job.user_id, f"inactivity-summary:{run_id}",
                    f"postgres://inactivity-generation/{run_id}", job.correlation_id,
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
                    await connection.execute(
                        """INSERT INTO notifications(id,tenant_id,user_id,event_type,title,body,deep_link,correlation_id)
                           VALUES($1,$2,$3,'inactivity_papers_selected',$4,$5,$6,$7)""",
                        uuid4(), job.tenant_id, job.user_id,
                        notif_title, notif_body,
                        f"/daily-lists/{local_date.isoformat()}", job.correlation_id,
                    )
                await connection.execute(
                    """UPDATE inactivity_generation_runs SET status='selected',updated_at=now(),version=version+1
                       WHERE id=$1""", run_id,
                )
        return InactivityRunResult(local_date=local_date, selected_count=len(selected))

    async def persist_summary(self, job: Job) -> bool | None:
        run_id = _run_id_from_payload(job.payload_ref)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                run = await connection.fetchrow(
                    """SELECT status,local_date FROM inactivity_generation_runs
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
                       ORDER BY item.selection_rank ASC""", run_id,
                )
                if not states:
                    return True
                if any(str(row["status"]) not in {"succeeded", "failed", "cancelled"} for row in states):
                    return None
                succeeded = [row for row in states if str(row["status"]) == "succeeded"]
                if succeeded:
                    first_paper = succeeded[0]
                    report_row = await connection.fetchrow(
                        """SELECT id FROM reports
                           WHERE paper_id=$1 AND tenant_id=$2 AND user_id=$3 AND status='report_ready'
                           ORDER BY created_at DESC LIMIT 1""",
                        first_paper["paper_id"], job.tenant_id, job.user_id,
                    )
                    report_id = str(report_row["id"]) if report_row else None
                    deep_link = f"/reports/{report_id}" if report_id else "/library?source=autonomous"

                    raw_title = str(first_paper["title"] or "Paper").strip()
                    paper_title = raw_title[:57] + "..." if len(raw_title) > 60 else raw_title

                    if len(succeeded) == 1:
                        title = f"Autonomous Summary: {paper_title}"
                        body = f"Analysis report for '{paper_title}' is ready to read."
                    else:
                        title = f"{len(succeeded)} Autonomous Summaries Ready"
                        body = f"Generated {len(succeeded)} reports starting with '{paper_title}'."

                    await connection.execute(
                        """INSERT INTO notifications(id,tenant_id,user_id,event_type,title,body,deep_link,correlation_id)
                           VALUES($1,$2,$3,'autonomous_summary_ready',$4,$5,$6,$7)""",
                        uuid4(), job.tenant_id, job.user_id,
                        title, body, deep_link, job.correlation_id,
                    )
                await connection.execute(
                    """UPDATE inactivity_generation_runs SET status='notified',updated_at=now(),version=version+1
                       WHERE id=$1""", run_id,
                )
                return True
