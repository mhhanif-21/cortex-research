"""Pengujian PostgreSQL untuk kolom dan trigger migrasi runtime Fase 2."""

import os
import json
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from persistence.cortex_namespace import HEAD


@pytest.mark.asyncio
async def test_fase2_runtime_schema_defaults_and_durable_report_timestamp():
    """Skema migrasi memberi default aman dan menyimpan keberhasilan lintas penghapusan laporan."""
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        tenant, user, paper_id = uuid4(), uuid4(), uuid4()
        await pool.execute(
            """INSERT INTO user_settings
            (id,tenant_id,user_id,timezone,fetch_time,notification_time)
            VALUES($1,$2,$3,'Asia/Jakarta','08:30','09:00')""",
            uuid4(), tenant, user,
        )
        await pool.execute(
            """INSERT INTO papers
            (id,tenant_id,user_id,arxiv_id,source_revision,title,status)
            VALUES($1,$2,$3,$4,'v1','Migration paper','discovered')""",
            paper_id, tenant, user, f"2610.{uuid4().int % 100000:05d}",
        )
        old_date = date(2020, 1, 2)
        daily_list_id, item_id = uuid4(), uuid4()
        await pool.execute(
            """INSERT INTO daily_lists(id,tenant_id,user_id,local_date,status)
            VALUES($1,$2,$3,$4,'active')""",
            daily_list_id, tenant, user, old_date,
        )
        await pool.execute(
            """INSERT INTO daily_list_items
            (id,tenant_id,user_id,daily_list_id,paper_id,rank)
            VALUES($1,$2,$3,$4,$5,1)""",
            item_id, tenant, user, daily_list_id, paper_id,
        )
        window = await pool.fetchrow(
            "SELECT available_at,expires_at FROM daily_lists WHERE id=$1", daily_list_id
        )
        expected = await pool.fetchval(
            "SELECT ($1::date + time '08:30') AT TIME ZONE 'Asia/Jakarta'", old_date
        )
        defaults = await pool.fetchrow(
            """SELECT paper.decision, paper.decision_actor, paper.decided_at,
                      item.decision AS item_decision, item.decision_actor AS item_actor,
                      item.decided_at AS item_decided_at
               FROM papers paper JOIN daily_list_items item ON item.paper_id=paper.id
               WHERE paper.id=$1""",
            paper_id,
        )

        report_id = uuid4()
        generated_at = datetime.now(timezone.utc) - timedelta(minutes=3)
        await pool.execute(
            """INSERT INTO reports
            (id,tenant_id,user_id,paper_id,content_markdown,status,generated_at)
            VALUES($1,$2,$3,$4,'# Complete','report_ready',$5)""",
            report_id, tenant, user, paper_id, generated_at,
        )
        await pool.execute("UPDATE reports SET deleted_at=now() WHERE id=$1", report_id)
        saved_time = await pool.fetchval(
            "SELECT report_generated_at FROM papers WHERE id=$1", paper_id
        )
        now = datetime.now(timezone.utc)
        await pool.execute(
            """INSERT INTO arxiv_daily_counts
            (tenant_id,user_id,local_date,count,updated_at,timezone,category_codes,refresh_hour)
            VALUES($1,$2,$3,0,$4,'Asia/Jakarta',ARRAY[]::text[],$4)""",
            tenant, user, date.today(), now,
        )
        counter_defaults = await pool.fetchrow(
            """SELECT announcement_date,source_timezone,category_counts,data_status,last_success_at
            FROM arxiv_daily_counts WHERE tenant_id=$1 AND user_id=$2""",
            tenant, user,
        )

        assert window["available_at"] == expected
        assert window["expires_at"] == expected + timedelta(hours=24)
        assert window["expires_at"] < datetime.now(timezone.utc)
        assert defaults["decision"] == defaults["item_decision"] == "undecided"
        assert defaults["decision_actor"] == defaults["item_actor"] == "unknown"
        assert defaults["decided_at"] is defaults["item_decided_at"] is None
        assert saved_time == generated_at
        assert counter_defaults["announcement_date"] is None
        assert counter_defaults["source_timezone"] == "America/New_York"
        categories = counter_defaults["category_counts"]
        if isinstance(categories, str):
            categories = json.loads(categories)
        assert categories == {}
        assert counter_defaults["data_status"] == "unavailable"
        assert counter_defaults["last_success_at"] is None

        columns = await pool.fetch(
            """SELECT table_name,column_name FROM information_schema.columns
            WHERE table_schema='cortex' AND table_name = ANY($1::text[])""",
            ["custom_search_sessions", "custom_search_candidates", "arxiv_daily_counts"],
        )
        present = {(row["table_name"], row["column_name"]) for row in columns}
        assert {
            ("custom_search_sessions", "finalized_at"),
            ("custom_search_sessions", "finalized_by"),
            ("custom_search_candidates", "decision"),
            ("custom_search_candidates", "decision_actor"),
            ("custom_search_candidates", "decided_at"),
            ("arxiv_daily_counts", "announcement_date"),
            ("arxiv_daily_counts", "source_timezone"),
            ("arxiv_daily_counts", "category_counts"),
            ("arxiv_daily_counts", "data_status"),
            ("arxiv_daily_counts", "last_success_at"),
        } <= present
    finally:
        await pool.close()


def test_fase2_runtime_remains_in_the_single_alembic_chain():
    """Revisi runtime Fase 2 dan namespace tetap berada pada satu rantai migrasi."""
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == [HEAD]
    lineage = {
        revision.revision
        for revision in script.walk_revisions("b8fase2runtime01", HEAD)
    }
    assert "b9cortexnamespace01" in lineage
    assert script.get_revision("b9cortexnamespace01").down_revision == "b8fase2runtime01"
