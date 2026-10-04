import os
import time
import subprocess
import psycopg2
import pytest

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex")

@pytest.fixture(scope="session", autouse=True)
def run_migrations():
    """Ensures the isolated test DB is migrated exactly once per test session."""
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

@pytest.fixture(scope="function")
def empty_db():
    """Provides a cleanly truncated database for isolated tests."""
    conn = psycopg2.connect(DB_URL)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("""
        DO $$ DECLARE
            r RECORD;
        BEGIN
            FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename != 'alembic_version') LOOP
                EXECUTE 'TRUNCATE TABLE public.' || quote_ident(r.tablename) || ' CASCADE';
            END LOOP;
        END $$;
    """)
    cur.execute("TRUNCATE auth.users CASCADE;")
    conn.close()
    yield
