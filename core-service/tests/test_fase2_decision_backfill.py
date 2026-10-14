"""Pengujian migrasi keputusan historis pada skema PostgreSQL terisolasi."""

from __future__ import annotations

import importlib.util
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text


def _migration_module():
    """Memuat revisi Fase 2 tanpa mengubah status database pengujian utama."""
    path = Path(__file__).parents[1] / "alembic" / "versions" / "b8fase2runtime.py"
    spec = importlib.util.spec_from_file_location("fase2_runtime_migration", path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_fase2_migration_backfills_only_proven_scoped_decisions():
    """Keputusan historis diisi dari bukti scoped dan aktor tak terverifikasi tetap unknown."""
    database_url = os.environ["DATABASE_URL"]
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg2://", 1)
    elif database_url.startswith("postgresql+asyncpg://"):
        database_url = database_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
    engine = create_engine(database_url)
    schema = f"fase2_backfill_{uuid4().hex}"
    tenant, user, other_user = uuid4(), uuid4(), uuid4()
    now = datetime(2026, 10, 13, tzinfo=timezone.utc)

    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        with engine.connect() as connection:
            connection.execute(text(f'SET search_path TO "{schema}", public'))
            _create_legacy_tables(connection)
            paper_ids = {name: uuid4() for name in (
                "daily_selected", "daily_rejected", "custom_selected", "custom_rejected",
                "llm_selected", "llm_returned", "manual_rejected", "undone", "requested",
                "wrong_scope", "unknown",
            )}
            for name, paper_id in paper_ids.items():
                owner = user
                connection.execute(text("""INSERT INTO papers
                    (id,tenant_id,user_id,arxiv_id,source_revision,status,created_at,updated_at,version)
                    VALUES(:id,:tenant,:user,:arxiv,'v1','discovered',:now,:now,1)"""), {
                    "id": str(paper_id), "tenant": str(tenant), "user": str(owner),
                    "arxiv": f"2610.{uuid4().int % 100000:05d}", "now": now,
                })

            daily_id = uuid4()
            connection.execute(text("""INSERT INTO daily_lists
                (id,tenant_id,user_id,local_date,status,created_at,updated_at,version)
                VALUES(:id,:tenant,:user,:day,'active',:now,:now,1)"""), {
                "id": str(daily_id), "tenant": str(tenant), "user": str(user),
                "day": date(2026, 10, 12), "now": now,
            })
            for index, name in enumerate(("daily_selected", "daily_rejected"), start=1):
                connection.execute(text("""INSERT INTO daily_list_items
                    (id,tenant_id,user_id,daily_list_id,paper_id,rank,created_at,updated_at,version)
                    VALUES(:id,:tenant,:user,:list,:paper,:rank,:now,:now,1)"""), {
                    "id": str(uuid4()), "tenant": str(tenant), "user": str(user),
                    "list": str(daily_id), "paper": str(paper_ids[name]), "rank": index, "now": now,
                })
            _audit(connection, tenant, user, "daily_list_manual_finalized", "daily_list", str(daily_id),
                   {"selected_paper_ids": [str(paper_ids["daily_selected"])]}, now)

            session_id = uuid4()
            connection.execute(text("""INSERT INTO custom_search_sessions
                (id,tenant_id,user_id,status,created_at,updated_at,version)
                VALUES(:id,:tenant,:user,'active',:now,:now,1)"""), {
                "id": str(session_id), "tenant": str(tenant), "user": str(user), "now": now,
            })
            candidate_ids = {name: uuid4() for name in ("custom_selected", "custom_rejected")}
            for name, candidate_id in candidate_ids.items():
                paper_id = paper_ids[name]
                paper = connection.execute(text("SELECT arxiv_id FROM papers WHERE id=:id"), {"id": str(paper_id)}).one()
                connection.execute(text("""INSERT INTO custom_search_candidates
                    (id,session_id,tenant_id,user_id,arxiv_id,source_revision,title,authors,abstract_en,
                     published_at,source_url,search_rank,created_at)
                    VALUES(:id,:session,:tenant,:user,:arxiv,'v1','title','[]'::jsonb,'abstract',
                           :now,'https://arxiv.org/abs/2610.00001',:rank,:now)"""), {
                    "id": str(candidate_id), "session": str(session_id), "tenant": str(tenant),
                    "user": str(user), "arxiv": paper.arxiv_id, "now": now,
                    "rank": 1 if name == "custom_selected" else 2,
                })
            _audit(connection, tenant, user, "custom_search_finalized", "custom_search_session",
                   str(session_id), {"selected_candidate_ids": [str(candidate_ids["custom_selected"])]}, now)

            for name, event in (("llm_selected", "inactivity_selected"), ("llm_returned", "inactivity_returned"),
                                ("manual_rejected", "triage_applied"), ("undone", "triage_undone"),
                                ("requested", "report_requested")):
                metadata = {"source": "daily_list_batch"} if name == "requested" else {}
                reason = "reject" if name == "manual_rejected" else "accept" if name == "requested" else None
                _audit(connection, tenant, user, event, "paper", str(paper_ids[name]), metadata, now, reason)
            _audit(connection, tenant, other_user, "triage_applied", "paper", str(paper_ids["wrong_scope"]), {}, now, "reject")
            _audit(connection, tenant, user, "report_requested", "paper", str(paper_ids["unknown"]), {"source": "manual"}, now, "accept")
            _audit(connection, tenant, user, "inactivity_selected", "paper", "not-a-uuid", {}, now)

            migration = _migration_module()
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()

            rows = connection.execute(text("SELECT id,decision,decision_actor,decided_at FROM papers")).mappings()
            decisions = {str(row["id"]): row for row in rows}
            assert (decisions[str(paper_ids["daily_selected"])]["decision"], decisions[str(paper_ids["daily_selected"])]["decision_actor"]) == ("selected", "user")
            assert (decisions[str(paper_ids["daily_rejected"])]["decision"], decisions[str(paper_ids["daily_rejected"])]["decision_actor"]) == ("rejected", "user")
            assert (decisions[str(paper_ids["custom_selected"])]["decision"], decisions[str(paper_ids["custom_selected"])]["decision_actor"]) == ("selected", "user")
            assert (decisions[str(paper_ids["custom_rejected"])]["decision"], decisions[str(paper_ids["custom_rejected"])]["decision_actor"]) == ("rejected", "user")
            assert (decisions[str(paper_ids["llm_selected"])]["decision"], decisions[str(paper_ids["llm_selected"])]["decision_actor"]) == ("selected", "llm")
            assert (decisions[str(paper_ids["llm_returned"])]["decision"], decisions[str(paper_ids["llm_returned"])]["decision_actor"]) == ("skipped", "llm")
            assert (decisions[str(paper_ids["manual_rejected"])]["decision"], decisions[str(paper_ids["manual_rejected"])]["decision_actor"]) == ("rejected", "user")
            assert (decisions[str(paper_ids["undone"])]["decision"], decisions[str(paper_ids["undone"])]["decision_actor"]) == ("undecided", "unknown")
            assert decisions[str(paper_ids["unknown"])]["decision_actor"] == "unknown"
            assert decisions[str(paper_ids["wrong_scope"])]["decision_actor"] == "unknown"
            daily = connection.execute(text("SELECT finalized_by FROM daily_lists WHERE id=:id"), {"id": str(daily_id)}).one()
            assert daily.finalized_by == "user"
            session = connection.execute(text("SELECT finalized_by,status FROM custom_search_sessions WHERE id=:id"), {"id": str(session_id)}).one()
            assert (session.finalized_by, session.status) == ("user", "completed")
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


def _audit(connection, tenant, user, event, entity_type, entity_id, metadata, created_at, reason=None):
    """Menyisipkan satu bukti audit pada skema uji."""
    connection.execute(text("""INSERT INTO audit_log
        (id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata,created_at)
        VALUES(:id,:tenant,:user,:event,:type,:entity,:reason,CAST(:metadata AS jsonb),:created)"""), {
        "id": str(uuid4()), "tenant": str(tenant), "user": str(user), "event": event,
        "type": entity_type, "entity": entity_id, "reason": reason,
        "metadata": json.dumps(metadata), "created": created_at,
    })


def _create_legacy_tables(connection):
    """Membangun hanya tabel pre-migrasi yang dibutuhkan oleh revisi Fase 2."""
    statements = (
        "CREATE TABLE papers(id uuid,tenant_id uuid,user_id uuid,arxiv_id text,source_revision text,status text,created_at timestamptz,updated_at timestamptz,version integer)",
        "CREATE TABLE daily_lists(id uuid,tenant_id uuid,user_id uuid,local_date date,status text,created_at timestamptz,updated_at timestamptz,version integer)",
        "CREATE TABLE daily_list_items(id uuid,tenant_id uuid,user_id uuid,daily_list_id uuid,paper_id uuid,rank integer,triage_state text,created_at timestamptz,updated_at timestamptz,version integer)",
        "CREATE TABLE user_settings(tenant_id uuid,user_id uuid,fetch_time time,timezone text)",
        "CREATE TABLE custom_search_sessions(id uuid,tenant_id uuid,user_id uuid,status text,created_at timestamptz,updated_at timestamptz,version integer)",
        "CREATE TABLE custom_search_candidates(id uuid,session_id uuid,tenant_id uuid,user_id uuid,arxiv_id text,source_revision text,title text,authors jsonb,abstract_en text,published_at timestamptz,source_url text,search_rank integer,user_action text,created_at timestamptz)",
        "CREATE TABLE arxiv_daily_counts(tenant_id uuid,user_id uuid,local_date date,count integer,updated_at timestamptz,timezone text,category_codes text[],refresh_hour timestamptz)",
        "CREATE TABLE reports(id uuid,tenant_id uuid,user_id uuid,paper_id uuid,status text,generated_at timestamptz,created_at timestamptz,updated_at timestamptz)",
        "CREATE TABLE audit_log(id uuid,tenant_id uuid,user_id uuid,event_type text,entity_type text,entity_id text,reason text,metadata jsonb,created_at timestamptz)",
    )
    for statement in statements:
        connection.execute(text(statement))
