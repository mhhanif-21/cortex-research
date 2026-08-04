import os
import time
import subprocess
import psycopg2
import pytest

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex")

def test_migration_applies_cleanly():
    # Wait for DB to be ready
    for i in range(30):
        try:
            conn = psycopg2.connect(DB_URL)
            conn.close()
            break
        except Exception:
            time.sleep(1)
    else:
        pytest.fail("Database did not become ready")

    # Run alembic upgrade head
    result = subprocess.run(["alembic", "upgrade", "head"], cwd="/workspace/core-service", capture_output=True, text=True)
    assert result.returncode == 0, f"Alembic upgrade failed:\n{result.stderr}\n{result.stdout}"

def test_required_tables_exist():
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()
    cur.execute("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public'
    """)
    tables = {row[0] for row in cur.fetchall()}
    
    expected_tables = {
        "profiles", "memberships", "invitations", "user_settings",
        "categories", "research_goals", "topic_slots", "topic_plans", "topic_plan_items",
        "historical_pointers", "papers", "daily_lists", "daily_list_items",
        "triage_decisions", "exclusions", "reports", "report_signals",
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
    
    # Check for Alembic table
    assert "alembic_version" in tables

def test_score_constraints_enforced():
    conn = psycopg2.connect(DB_URL)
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
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()
    cur.execute("""
        SELECT conname
        FROM pg_constraint c
        JOIN pg_class t ON c.conrelid = t.oid
        WHERE t.relname = 'memberships' AND contype = 'u';
    """)
    constraints = cur.fetchall()
    assert len(constraints) > 0, "Unique constraint missing on memberships"
