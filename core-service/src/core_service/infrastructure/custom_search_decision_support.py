"""Operasi persistensi keputusan dan replay untuk sesi pencarian kustom."""

from datetime import datetime, timedelta
import json
import os
from typing import Any
from uuid import UUID, uuid4

DEFAULT_SESSION_TTL = timedelta(hours=24)


def configured_custom_search_daily_quota(default: int = 50) -> int:
    """Membaca batas laporan kustom harian dengan nilai default yang diberikan."""
    raw = os.getenv("CUSTOM_SEARCH_REPORT_DAILY_QUOTA", "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError("CUSTOM_SEARCH_REPORT_DAILY_QUOTA must be an integer from 1 to 100") from exc
    if not 1 <= value <= 100:
        raise ValueError("CUSTOM_SEARCH_REPORT_DAILY_QUOTA must be an integer from 1 to 100")
    return value


async def persist_candidate_decision(
    conn: Any,
    candidate_id: UUID,
    paper_id: UUID,
    tenant: UUID,
    user: UUID,
    decision: str,
    decided_at: datetime,
) -> None:
    """Mencatat keputusan final pada kandidat dan paper yang terkait."""
    user_action = "selected" if decision == "selected" else "skipped"
    await conn.execute(
        """UPDATE custom_search_candidates
           SET user_action=$1, decision=$2, decision_actor='user', decided_at=$3
           WHERE id=$4 AND tenant_id=$5 AND user_id=$6""",
        user_action, decision, decided_at, candidate_id, tenant, user,
    )
    await conn.execute(
        """UPDATE papers SET decision=$1, decision_actor='user', decided_at=$2,
                  updated_at=$2, version=version+1
           WHERE id=$3 AND tenant_id=$4 AND user_id=$5""",
        decision, decided_at, paper_id, tenant, user,
    )


async def persist_session_finalization(
    conn: Any,
    tenant: UUID,
    user: UUID,
    session_id: UUID,
    selected_candidate_ids: list[UUID],
    idempotency_key: str,
    correlation_id: UUID,
    format_reference: dict | None = None,
) -> None:
    """Mencatat identitas permintaan final agar replay sesi dapat diverifikasi."""
    await conn.execute(
        """INSERT INTO audit_log(
               id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,correlation_id
           ) VALUES($1,$2,$3,'custom_search_finalized','custom_search_session',$4,
                    'custom_search_generate',$5::jsonb,$6)""",
        uuid4(), tenant, user, str(session_id),
        json.dumps({"idempotency_key": idempotency_key,
                    "selected_candidate_ids": sorted(str(value) for value in selected_candidate_ids),
                    "format_reference": format_reference}),
        correlation_id,
    )


async def load_completed_replay(
    conn: Any,
    tenant: UUID,
    user: UUID,
    session_id: UUID,
    selected_candidate_ids: list[UUID],
    idempotency_key: str,
    *, requested_pipeline=None, requested_format=None, requested_revision=None,
) -> tuple[int, int, list[dict]] | None:
    """Memulihkan respons sukses hanya untuk pilihan kandidat yang sama persis."""
    finalization = await conn.fetchrow(
        """SELECT metadata->>'selected_candidate_ids' AS selected_candidate_ids, metadata->'format_reference' AS format_reference
           FROM audit_log WHERE tenant_id=$1 AND user_id=$2
             AND event_type='custom_search_finalized' AND entity_type='custom_search_session'
             AND entity_id=$3 AND metadata->>'idempotency_key'=$4""",
        tenant, user, str(session_id), idempotency_key,
    )
    if finalization is None:
        return None
    reference = finalization["format_reference"] or {}
    if isinstance(reference, str):
        reference = json.loads(reference)
    if requested_pipeline is not None and reference and reference.get("pipeline_version") != requested_pipeline:
        return None
    if requested_format is not None and (reference.get("format_id") != str(requested_format) or
            reference.get("format_revision") != requested_revision):
        return None
    recorded = {UUID(str(value)) for value in json.loads(finalization["selected_candidate_ids"])}
    if recorded != set(selected_candidate_ids):
        return None
    rows = await conn.fetch(
        """SELECT id, arxiv_id, source_revision, title, user_action
           FROM custom_search_candidates WHERE session_id=$1 AND tenant_id=$2 AND user_id=$3
           ORDER BY search_rank""",
        session_id, tenant, user,
    )
    selected = {row["id"] for row in rows if row["user_action"] == "selected"}
    if selected != set(selected_candidate_ids):
        return None
    generated: list[dict] = []
    for row in rows:
        if row["user_action"] != "selected":
            continue
        paper = await conn.fetchrow(
            """SELECT id FROM papers WHERE tenant_id=$1 AND user_id=$2
               AND arxiv_id=$3 AND source_revision=$4""",
            tenant, user, row["arxiv_id"], row["source_revision"],
        )
        if paper is None:
            return None
        job = await conn.fetchrow(
            """SELECT job_id FROM job_queue WHERE tenant_id=$1 AND user_id=$2
               AND job_type=$5 AND business_key LIKE $3
               AND idempotency_key=$4 ORDER BY created_at DESC LIMIT 1""",
            tenant, user,
            f"custom:{reference['format_id']}:{paper['id']}" if reference.get('format_id') else f"report:%:{paper['id']}",
            f"{idempotency_key}_{paper['id']}",
            "custom_format_report" if reference.get('format_id') else "report_generation_v2",
        )
        if job is None:
            return None
        generated.append({
            "paper_id": str(paper["id"]), "job_id": str(job["job_id"]), "title": row["title"],
        })
    return len(generated), len(rows) - len(generated), generated
