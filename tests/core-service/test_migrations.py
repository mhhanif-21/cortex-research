import os
import time
import subprocess
import psycopg2
import pytest

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex")


def test_required_tables_exist():
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = conn.cursor()
    cur.execute("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'cortex'
    """)
    tables = {row[0] for row in cur.fetchall()}
    
    expected_tables = {
        "profiles", "memberships", "invitations", "user_settings",
        "categories", "research_goals", "topic_slots", "topic_plans", "topic_plan_items",
        "historical_pointers", "papers", "daily_lists", "daily_list_items",
        "triage_decisions", "exclusions", "reports", "report_signals",
        "report_pipeline_artifacts",
        "report_contribution_tags", "ratings", "compressed_signals",
        "weekly_digests", "monthly_insights", "job_queue", "job_attempts",
        "job_events", "notifications", "notification_deliveries",
        "device_registrations", "audit_log", "quota_usage_log",
        "llm_call_log", "training_examples", "embeddings",
        "model_registry", "model_metrics", "model_assignments",
        "score_explanations"
    }
    
    missing = expected_tables - tables
    assert not missing, f"Missing required tables: {missing}"
    
    # Pastikan riwayat migrasi berada pada namespace aplikasi.
    assert "alembic_version" in tables


def test_v2_report_artifacts_have_rls_and_scope_index():
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = conn.cursor()
    cur.execute(
        "SELECT relrowsecurity FROM pg_class WHERE oid = 'cortex.report_pipeline_artifacts'::regclass"
    )
    assert cur.fetchone()[0] is True

    cur.execute(
        """
        SELECT indexdef
        FROM pg_indexes
        WHERE schemaname = 'cortex' AND tablename = 'report_pipeline_artifacts'
        """
    )
    index_definitions = " ".join(row[0] for row in cur.fetchall())
    assert "tenant_id" in index_definitions
    assert "user_id" in index_definitions
    conn.close()


def test_report_artifacts_support_generic_format_payload():
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = conn.cursor()
    cur.execute(
        """
        SELECT column_name, is_nullable
        FROM information_schema.columns
        WHERE table_name = 'report_pipeline_artifacts'
          AND column_name IN ('format_payload', 'rendered_html', 'section_bodies_json')
        """
    )
    columns = {row[0]: row[1] for row in cur.fetchall()}
    assert "format_payload" in columns
    assert columns["rendered_html"] == "YES"
    assert columns["section_bodies_json"] == "YES"
    cur.execute(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_name = 'report_pipeline_artifacts' AND column_name = 'format_payload'"
    )
    assert cur.fetchone()[0] == "jsonb"
    conn.close()


def test_score_constraints_enforced():
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = conn.cursor()
    
    cur.execute("""
        SELECT conname, pg_get_constraintdef(c.oid)
        FROM pg_constraint c
        JOIN pg_class t ON c.conrelid = t.oid
        WHERE t.relname = 'ratings' AND contype = 'c';
    """)
    constraints = cur.fetchall()
    has_score_check = any("score >= 1" in defn and "score <= 10" in defn for _, defn in constraints)
    assert has_score_check, "Score check constraint missing on ratings table"

def test_unique_constraints_enforced():
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = conn.cursor()
    cur.execute("""
        SELECT conname
        FROM pg_constraint c
        JOIN pg_class t ON c.conrelid = t.oid
        WHERE t.relname = 'memberships' AND contype = 'u';
    """)
    constraints = cur.fetchall()
    assert len(constraints) > 0, "Unique constraint missing on memberships"

def test_required_enums_exist():
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = conn.cursor()
    cur.execute("""
        SELECT typname 
        FROM pg_type 
        WHERE typtype = 'e'
    """)
    enums = {row[0] for row in cur.fetchall()}
    
    expected_enums = {
        "membership_role", "membership_status", "invitation_status",
        "paper_status", "job_status", "model_lifecycle"
    }
    
    missing = expected_enums - enums
    assert not missing, f"Missing required enums: {missing}"

def test_invalid_insert_fails():
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    conn.autocommit = True
    cur = conn.cursor()
    
    cur.execute("INSERT INTO auth.users(id) VALUES (gen_random_uuid()) RETURNING id")
    uid = cur.fetchone()[0]
    
    cur.execute("INSERT INTO papers(id, tenant_id, user_id, arxiv_id, source_revision, title, status) VALUES (gen_random_uuid(), gen_random_uuid(), %s, '123', 'v1', 'T', 'discovered') RETURNING id", (uid,))
    pid = cur.fetchone()[0]

    cur.execute("INSERT INTO reports(id, tenant_id, user_id, paper_id) VALUES (gen_random_uuid(), gen_random_uuid(), %s, %s) RETURNING id", (uid, pid))
    rid = cur.fetchone()[0]

    with pytest.raises(psycopg2.errors.CheckViolation):
        cur.execute("INSERT INTO ratings (id, tenant_id, user_id, report_id, score) VALUES (gen_random_uuid(), gen_random_uuid(), %s, %s, 15)", (uid, rid))
    
    conn.close()
