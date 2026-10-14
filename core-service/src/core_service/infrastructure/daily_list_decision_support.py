"""Operasi keputusan final untuk snapshot daftar harian."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4


async def persist_user_decisions(
    conn: Any,
    tenant: UUID,
    user: UUID,
    list_id: UUID,
    items: list[Any],
    selected: set[UUID],
    decided_at: datetime,
) -> None:
    """Menyimpan keputusan pengguna pada paper, snapshot, dan daftar dalam transaksi."""
    for row in items:
        paper_id = UUID(str(row["paper_id"]))
        decision = "selected" if paper_id in selected else "rejected"
        await conn.execute(
            """UPDATE papers SET decision=$1, decision_actor='user', decided_at=$2,
                      updated_at=$2, version=version+1
               WHERE id=$3 AND tenant_id=$4 AND user_id=$5""",
            decision, decided_at, paper_id, tenant, user,
        )
        await conn.execute(
            """UPDATE daily_list_items SET decision=$1, decision_actor='user', decided_at=$2,
                      triage_state=$3, updated_at=$2
               WHERE daily_list_id=$4 AND tenant_id=$5 AND user_id=$6 AND paper_id=$7""",
            decision, decided_at, "selected" if paper_id in selected else "skipped",
            list_id, tenant, user, paper_id,
        )
    await conn.execute(
        """UPDATE daily_lists SET finalized_at=$1, finalized_by='user', updated_at=$1
           WHERE id=$2 AND tenant_id=$3 AND user_id=$4 AND finalized_at IS NULL""",
        decided_at, list_id, tenant, user,
    )


async def exclude_unselected(
    conn: Any, tenant: UUID, user: UUID, list_id: UUID,
    items: list[Any], selected: set[UUID],
) -> int:
    """Mencatat exclusion pengguna dan mengembalikan jumlah exclusion baru."""
    skipped = 0
    for row in items:
        paper_id = UUID(str(row["paper_id"]))
        if paper_id in selected or str(row["status"]) not in {
            "offered", "discovered", "pending_triage", "accepted", "deferred",
        }:
            continue
        has_decision = await conn.fetchval(
            """SELECT EXISTS(SELECT 1 FROM triage_decisions
               WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3)""",
            tenant, user, paper_id,
        )
        if has_decision:
            continue
        result = await conn.execute(
            """INSERT INTO exclusions(id,tenant_id,user_id,paper_id,reason)
               VALUES($1,$2,$3,$4,'unselected_daily')
               ON CONFLICT(user_id,paper_id) DO NOTHING""",
            uuid4(), tenant, user, paper_id,
        )
        if result.endswith("1"):
            skipped += 1
    return skipped
