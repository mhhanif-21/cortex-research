"""Verifikasi kebijakan RLS dan agregasi dashboard pada identitas pengguna terpisah."""

import os
import time
import subprocess
import psycopg2
import pytest
from psycopg2.extras import RealDictCursor
from uuid import uuid4

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex")


@pytest.fixture(scope="module")
def setup_data():
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    conn.autocommit = True
    cur = conn.cursor()
    
    tenant_a = "11111111-1111-1111-1111-111111111111"
    tenant_b = "22222222-2222-2222-2222-222222222222"
    owner_a = "aaaa1111-1111-1111-1111-111111111111"
    guest_a = "bbbb1111-1111-1111-1111-111111111111"
    revoked_guest_a = "cccc1111-1111-1111-1111-111111111111"
    owner_b = "aaaa2222-2222-2222-2222-222222222222"
    
    cur.execute("DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN CREATE ROLE authenticated; END IF; END $$;")
    cur.execute("GRANT USAGE ON SCHEMA cortex TO authenticated;")
    cur.execute("GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA cortex TO authenticated;")
    cur.execute("GRANT USAGE ON SCHEMA auth TO authenticated;")
    cur.execute("GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA auth TO authenticated;")
    
    cur.execute("TRUNCATE auth.users CASCADE;")
    
    for uid in (owner_a, guest_a, revoked_guest_a, owner_b):
        cur.execute("INSERT INTO auth.users(id) VALUES (%s)", (uid,))
        
    cur.execute("INSERT INTO memberships (id, tenant_id, user_id, role, status) VALUES (gen_random_uuid(), %s, %s, 'owner', 'active')", (tenant_a, owner_a))
    cur.execute("INSERT INTO memberships (id, tenant_id, user_id, role, status) VALUES (gen_random_uuid(), %s, %s, 'guest', 'active')", (tenant_a, guest_a))
    cur.execute("INSERT INTO memberships (id, tenant_id, user_id, role, status) VALUES (gen_random_uuid(), %s, %s, 'guest', 'revoked')", (tenant_a, revoked_guest_a))
    cur.execute("INSERT INTO memberships (id, tenant_id, user_id, role, status) VALUES (gen_random_uuid(), %s, %s, 'owner', 'active')", (tenant_b, owner_b))

    cur.execute("INSERT INTO papers (id, tenant_id, user_id, arxiv_id, source_revision, title, status) VALUES (gen_random_uuid(), %s, %s, '123', 'v1', 'Paper A', 'discovered')", (tenant_a, owner_a))
    cur.execute("INSERT INTO papers (id, tenant_id, user_id, arxiv_id, source_revision, title, status) VALUES (gen_random_uuid(), %s, %s, '456', 'v1', 'Paper B', 'discovered')", (tenant_b, owner_b))

    cur.execute("INSERT INTO notifications (id, tenant_id, user_id, event_type) VALUES ('33333333-3333-3333-3333-333333333333', %s, %s, 'test_event')", (tenant_a, owner_a))

    return {
        "tenant_a": tenant_a, "tenant_b": tenant_b,
        "owner_a": owner_a, "guest_a": guest_a, "revoked_guest_a": revoked_guest_a, "owner_b": owner_b
    }

def as_user(conn, uid):
    cur = conn.cursor(cursor_factory=RealDictCursor)
    cur.execute("SET ROLE authenticated")
    cur.execute("SET LOCAL request.jwt.claims = %s", (f'{{"sub": "{uid}", "role": "authenticated"}}',))
    return cur

def test_owner_reads_own_tenant_rows(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data['owner_a'])
    
    cur.execute("SELECT * FROM papers")
    rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0]['title'] == 'Paper A'

def test_guest_cannot_read_other_guest_rows(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data['guest_a'])
    
    cur.execute("SELECT * FROM papers")
    rows = cur.fetchall()
    assert len(rows) == 0

def test_revoked_guest_blocked(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data['revoked_guest_a'])
    
    cur.execute("SELECT * FROM memberships")
    rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0]['status'] == 'revoked'
    
    cur.execute("SELECT * FROM papers")
    assert len(cur.fetchall()) == 0

def test_cross_tenant_user_blocked(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data['owner_b'])
    
    cur.execute("SELECT * FROM papers")
    rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0]['title'] == 'Paper B'

def test_notification_read_marker(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data['owner_a'])
    
    cur.execute("UPDATE notifications SET read_at = now() WHERE id = '33333333-3333-3333-3333-333333333333' RETURNING id")
    rows = cur.fetchall()
    assert len(rows) == 1
    conn.commit()
    conn.close()

    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data['owner_b'])
    
    cur.execute("UPDATE notifications SET read_at = now() WHERE id = '33333333-3333-3333-3333-333333333333' RETURNING id")
    rows = cur.fetchall()
    assert len(rows) == 0

def test_owner_can_insert_own_paper(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data['owner_a'])
    
    cur.execute("INSERT INTO papers (id, tenant_id, user_id, arxiv_id, source_revision, title, status) VALUES (gen_random_uuid(), %s, %s, '999', 'v1', 'New Paper', 'discovered') RETURNING id", (setup_data['tenant_a'], setup_data['owner_a']))
    rows = cur.fetchall()
    assert len(rows) == 1
    
    cur.execute("SELECT * FROM papers WHERE title = 'New Paper'")
    assert len(cur.fetchall()) == 1
    conn.commit()

def test_owner_can_update_own_paper(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data['owner_a'])
    
    cur.execute("UPDATE papers SET title = 'Updated Title' WHERE title = 'Paper A' RETURNING id")
    rows = cur.fetchall()
    assert len(rows) == 1
    conn.commit()

def test_user_cannot_spoof_insert(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data['owner_a'])
    
    # Try to insert a paper using owner_b's user_id
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        cur.execute("INSERT INTO papers (id, tenant_id, user_id, arxiv_id, source_revision, title, status) VALUES (gen_random_uuid(), %s, %s, '888', 'v1', 'Spoofed Paper', 'discovered')", (setup_data['tenant_a'], setup_data['owner_b']))


def test_dashboard_aggregate_cannot_count_other_users_or_tenants(setup_data):
    """Memastikan agregasi terisolasi oleh RLS serta identifier tenant dan pengguna."""
    from core_service.infrastructure.dashboard_runtime import DASHBOARD_COUNTS_SQL

    query = DASHBOARD_COUNTS_SQL.replace("$1", "%s").replace("$2", "%s")
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    try:
        cur = as_user(conn, setup_data["owner_a"])
        cur.execute(query, (setup_data["tenant_a"], setup_data["owner_a"]))
        assert sum(row["paper_count"] for row in cur.fetchall()) >= 1
        cur.execute(query, (setup_data["tenant_b"], setup_data["owner_b"]))
        assert cur.fetchall() == []
        cur.execute(query, (setup_data["tenant_b"], setup_data["owner_a"]))
        assert cur.fetchall() == []
        conn.rollback()

        cur = as_user(conn, setup_data["guest_a"])
        cur.execute(query, (setup_data["tenant_a"], setup_data["owner_a"]))
        assert cur.fetchall() == []
    finally:
        conn.rollback()
        conn.close()


def test_research_metrics_rls_counts_persisted_actors_only(setup_data):
    """Memastikan metrik memakai keputusan tersimpan dan tetap dibatasi RLS."""
    from core_service.infrastructure.dashboard_runtime import DASHBOARD_RESEARCH_METRICS_SQL

    generated_id, rejected_id, selected_id, skipped_id, unknown_id = [str(uuid4()) for _ in range(5)]
    paper_values = (
        (generated_id, setup_data["tenant_a"], setup_data["owner_a"], "metrics-generated", "undecided", "unknown"),
        (rejected_id, setup_data["tenant_a"], setup_data["owner_a"], "metrics-rejected", "rejected", "user"),
        (selected_id, setup_data["tenant_a"], setup_data["owner_a"], "metrics-selected", "selected", "llm"),
        (skipped_id, setup_data["tenant_a"], setup_data["owner_a"], "metrics-skipped", "skipped", "llm"),
        (unknown_id, setup_data["tenant_a"], setup_data["owner_a"], "metrics-unknown", "skipped", "unknown"),
    )
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    try:
        cur = conn.cursor()
        for paper_id, tenant_id, user_id, arxiv_id, decision, actor in paper_values:
            cur.execute(
                """INSERT INTO papers
                   (id,tenant_id,user_id,arxiv_id,source_revision,title,status,decision,decision_actor)
                   VALUES (%s,%s,%s,%s,'v1',%s,'discovered',%s,%s)""",
                (paper_id, tenant_id, user_id, arxiv_id, arxiv_id, decision, actor),
            )
        cur.execute("UPDATE papers SET report_generated_at=now() WHERE id=%s", (generated_id,))
        conn.commit()
    finally:
        conn.close()

    query = DASHBOARD_RESEARCH_METRICS_SQL.replace("$1", "%s").replace("$2", "%s")
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    try:
        cur = as_user(conn, setup_data["owner_a"])
        cur.execute(query, (setup_data["tenant_a"], setup_data["owner_a"]))
        assert dict(cur.fetchone()) == {
            "total_processed": 4, "reports_generated": 1, "rejected_by_user": 1,
            "selected_by_llm": 1, "skipped_by_llm": 1,
        }
        cur.execute(query, (setup_data["tenant_b"], setup_data["owner_b"]))
        assert dict(cur.fetchone()) == {
            "total_processed": 0, "reports_generated": 0, "rejected_by_user": 0,
            "selected_by_llm": 0, "skipped_by_llm": 0,
        }
        conn.rollback()

        cur = as_user(conn, setup_data["guest_a"])
        cur.execute(query, (setup_data["tenant_a"], setup_data["owner_a"]))
        assert dict(cur.fetchone()) == {
            "total_processed": 0, "reports_generated": 0, "rejected_by_user": 0,
            "selected_by_llm": 0, "skipped_by_llm": 0,
        }
        conn.rollback()
    finally:
        conn.close()

def test_arxiv_counter_rls_requires_own_user_and_active_tenant(setup_data):
    """Membatasi penghitung pada pengguna sendiri dengan membership tenant aktif."""
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    try:
        cur = conn.cursor()
        for tenant, user in (
            (setup_data["tenant_a"], setup_data["owner_a"]),
            (setup_data["tenant_b"], setup_data["owner_b"]),
            (setup_data["tenant_b"], setup_data["owner_a"]),
        ):
            cur.execute(
                """INSERT INTO arxiv_daily_counts
                   (tenant_id,user_id,local_date,count,updated_at,timezone,category_codes,refresh_hour)
                   VALUES (%s,%s,CURRENT_DATE,3,now(),'UTC',ARRAY['cs.LG'],now())""",
                (tenant, user),
            )
        conn.commit()
        cur = as_user(conn, setup_data["owner_a"])
        cur.execute("SELECT tenant_id, user_id FROM arxiv_daily_counts")
        rows = cur.fetchall()
        assert len(rows) == 1
        assert str(rows[0]["tenant_id"]) == setup_data["tenant_a"]
        assert str(rows[0]["user_id"]) == setup_data["owner_a"]
        conn.rollback()
        for user in (setup_data["guest_a"], setup_data["revoked_guest_a"]):
            cur = as_user(conn, user)
            cur.execute("SELECT count(*) AS count FROM arxiv_daily_counts")
            assert cur.fetchone()["count"] == 0
            conn.rollback()
    finally:
        conn.close()


def test_deleted_user_blocked(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    deleted_uid = "dddd1111-1111-1111-1111-111111111111"
    cur = as_user(conn, deleted_uid)
    
    cur.execute("SELECT * FROM papers")
    assert len(cur.fetchall()) == 0


def test_v2_report_artifact_is_user_scoped(setup_data):
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    conn.autocommit = True
    cur = conn.cursor()
    paper_id = str(uuid4())
    job_id = str(uuid4())
    report_id = str(uuid4())
    cur.execute(
        """
        INSERT INTO papers
            (id, tenant_id, user_id, arxiv_id, source_revision, title, status)
        VALUES (%s, %s, %s, 'rls-v2', 'v1', 'RLS v2 paper', 'report_ready')
        """,
        (paper_id, setup_data["tenant_a"], setup_data["owner_a"]),
    )
    cur.execute(
        """
        INSERT INTO job_queue
            (job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
             contract_version, status)
        VALUES (%s, %s, %s, 'report_generation_v2', 'rls-v2-business',
                'rls-v2-idempotency', '2.0', 'succeeded')
        """,
        (job_id, setup_data["tenant_a"], setup_data["owner_a"]),
    )
    cur.execute(
        """
        INSERT INTO reports
            (id, tenant_id, user_id, paper_id, job_id, pipeline_version,
             content_markdown, status, generated_at)
        VALUES (%s, %s, %s, %s, %s, 'html_single_paper_v2', '# RLS',
                'report_ready', now())
        """,
        (report_id, setup_data["tenant_a"], setup_data["owner_a"], paper_id, job_id),
    )
    cur.execute(
        """
        INSERT INTO report_pipeline_artifacts
            (id, report_id, tenant_id, user_id, job_id, run_id,
             pipeline_version, graph_version, source_hash,
             normalized_paper_json, content_plan_json, structure_plan_json,
             section_bodies_json, quality_result_json, provider_summary_json,
             signal_json, checkpoint_json, provenance_json,
             rendered_html, rendered_html_hash)
        VALUES (%s, %s, %s, %s, %s, %s, 'html_single_paper_v2', 'graph-v1',
                'source-hash', '{}'::jsonb, '{}'::jsonb, '{}'::jsonb,
                '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb,
                '{}'::jsonb, '{}'::jsonb, '<article>RLS</article>',
                'sha256:' || repeat('a', 64))
        """,
        (
            str(uuid4()), report_id, setup_data["tenant_a"],
            setup_data["owner_a"], job_id, str(uuid4()),
        ),
    )
    conn.close()

    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data["owner_a"])
    cur.execute("SELECT report_id FROM report_pipeline_artifacts")
    assert [str(row["report_id"]) for row in cur.fetchall()] == [report_id]
    conn.rollback()
    conn.close()

    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = as_user(conn, setup_data["owner_b"])
    cur.execute("SELECT report_id FROM report_pipeline_artifacts")
    assert cur.fetchall() == []
    conn.rollback()
    conn.close()

