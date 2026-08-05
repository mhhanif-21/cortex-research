import os
import time
import subprocess
import psycopg2
import pytest
from psycopg2.extras import RealDictCursor

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex")

@pytest.fixture(scope="module", autouse=True)
def run_migrations():
    for i in range(30):
        try:
            conn = psycopg2.connect(DB_URL)
            conn.close()
            break
        except Exception:
            time.sleep(1)
    else:
        pytest.fail("DB not ready")
        
    result = subprocess.run(["alembic", "upgrade", "head"], cwd="/workspace/core-service", capture_output=True, text=True)
    assert result.returncode == 0, f"Upgrade failed: {result.stderr}"

@pytest.fixture(scope="module")
def setup_data():
    conn = psycopg2.connect(DB_URL)
    conn.autocommit = True
    cur = conn.cursor()
    
    tenant_a = "11111111-1111-1111-1111-111111111111"
    tenant_b = "22222222-2222-2222-2222-222222222222"
    owner_a = "aaaa1111-1111-1111-1111-111111111111"
    guest_a = "bbbb1111-1111-1111-1111-111111111111"
    revoked_guest_a = "cccc1111-1111-1111-1111-111111111111"
    owner_b = "aaaa2222-2222-2222-2222-222222222222"
    
    cur.execute("DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN CREATE ROLE authenticated; END IF; END $$;")
    cur.execute("GRANT USAGE ON SCHEMA public TO authenticated;")
    cur.execute("GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO authenticated;")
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
    conn = psycopg2.connect(DB_URL)
    cur = as_user(conn, setup_data['owner_a'])
    
    cur.execute("SELECT * FROM papers")
    rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0]['title'] == 'Paper A'

def test_guest_cannot_read_other_guest_rows(setup_data):
    conn = psycopg2.connect(DB_URL)
    cur = as_user(conn, setup_data['guest_a'])
    
    cur.execute("SELECT * FROM papers")
    rows = cur.fetchall()
    assert len(rows) == 0

def test_revoked_guest_blocked(setup_data):
    conn = psycopg2.connect(DB_URL)
    cur = as_user(conn, setup_data['revoked_guest_a'])
    
    cur.execute("SELECT * FROM memberships")
    rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0]['status'] == 'revoked'
    
    cur.execute("SELECT * FROM papers")
    assert len(cur.fetchall()) == 0

def test_cross_tenant_user_blocked(setup_data):
    conn = psycopg2.connect(DB_URL)
    cur = as_user(conn, setup_data['owner_b'])
    
    cur.execute("SELECT * FROM papers")
    rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0]['title'] == 'Paper B'

def test_notification_read_marker(setup_data):
    conn = psycopg2.connect(DB_URL)
    cur = as_user(conn, setup_data['owner_a'])
    
    cur.execute("UPDATE notifications SET read_at = now() WHERE id = '33333333-3333-3333-3333-333333333333' RETURNING id")
    rows = cur.fetchall()
    assert len(rows) == 1
    conn.commit()
    conn.close()

    conn = psycopg2.connect(DB_URL)
    cur = as_user(conn, setup_data['owner_b'])
    
    cur.execute("UPDATE notifications SET read_at = now() WHERE id = '33333333-3333-3333-3333-333333333333' RETURNING id")
    rows = cur.fetchall()
    assert len(rows) == 0

def test_owner_can_insert_own_paper(setup_data):
    conn = psycopg2.connect(DB_URL)
    cur = as_user(conn, setup_data['owner_a'])
    
    cur.execute("INSERT INTO papers (id, tenant_id, user_id, arxiv_id, source_revision, title, status) VALUES (gen_random_uuid(), %s, %s, '999', 'v1', 'New Paper', 'discovered') RETURNING id", (setup_data['tenant_a'], setup_data['owner_a']))
    rows = cur.fetchall()
    assert len(rows) == 1
    
    cur.execute("SELECT * FROM papers WHERE title = 'New Paper'")
    assert len(cur.fetchall()) == 1
    conn.commit()

def test_owner_can_update_own_paper(setup_data):
    conn = psycopg2.connect(DB_URL)
    cur = as_user(conn, setup_data['owner_a'])
    
    cur.execute("UPDATE papers SET title = 'Updated Title' WHERE title = 'Paper A' RETURNING id")
    rows = cur.fetchall()
    assert len(rows) == 1
    conn.commit()

def test_user_cannot_spoof_insert(setup_data):
    conn = psycopg2.connect(DB_URL)
    cur = as_user(conn, setup_data['owner_a'])
    
    # Try to insert a paper using owner_b's user_id
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        cur.execute("INSERT INTO papers (id, tenant_id, user_id, arxiv_id, source_revision, title, status) VALUES (gen_random_uuid(), %s, %s, '888', 'v1', 'Spoofed Paper', 'discovered')", (setup_data['tenant_a'], setup_data['owner_b']))

