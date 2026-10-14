import os
import psycopg2

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex")

def test_harness_db_boots():
    """TC-001 & TC-002: DB boots and migrations apply cleanly (handled by conftest)."""
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = conn.cursor()
    cur.execute("SELECT 1")
    assert cur.fetchone()[0] == 1
    conn.close()

def test_fixture_cleanup_step1(empty_db):
    """TC-003 part 1: Insert data into an empty db."""
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    conn.autocommit = True
    cur = conn.cursor()
    
    # Need auth.users first because of FK constraints
    cur.execute("INSERT INTO auth.users(id) VALUES (gen_random_uuid()) RETURNING id")
    uid = cur.fetchone()[0]

    cur.execute("INSERT INTO profiles (user_id, display_name) VALUES (%s, 'Test User') RETURNING user_id", (uid,))
    row_id = cur.fetchone()[0]
    
    cur.execute("SELECT count(*) FROM profiles")
    assert cur.fetchone()[0] == 1
    conn.close()

def test_fixture_cleanup_step2(empty_db):
    """TC-003 part 2: Ensure db is clean again."""
    conn = psycopg2.connect(DB_URL, options="-c search_path=cortex,pg_catalog,public")
    cur = conn.cursor()
    
    cur.execute("SELECT count(*) FROM profiles")
    # Should be 0 because empty_db fixture truncated it
    assert cur.fetchone()[0] == 0
    conn.close()
