import os
import time
import subprocess
import psycopg2
import pytest
import pytest_asyncio
from support_database import create_test_pool

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex")

@pytest.fixture(scope="session", autouse=True)
def run_migrations():
    for i in range(30):
        try:
            conn = psycopg2.connect(
                DB_URL, options="-c search_path=cortex,pg_catalog,public,extensions"
            )
            conn.close()
            break
        except Exception:
            time.sleep(1)
    else:
        pytest.fail("DB not ready")
        
    # Migrations are located in core-service/alembic
    # We must run them from core-service directory
    core_service_dir = "/workspace/core-service"
    if not os.path.exists(core_service_dir):
        # Fallback for local non-docker runs
        core_service_dir = os.path.join(os.path.dirname(__file__), "../../../core-service")
    
    result = subprocess.run(["alembic", "upgrade", "head"], cwd=core_service_dir, capture_output=True, text=True)
    assert result.returncode == 0, f"Upgrade failed: {result.stderr}"

@pytest.fixture(scope="function")
def empty_db(run_migrations):
    conn = psycopg2.connect(
        DB_URL, options="-c search_path=cortex,pg_catalog,public,extensions"
    )
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("""
        DO $$ DECLARE
            r RECORD;
        BEGIN
            FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname = 'cortex' AND tablename != 'alembic_version') LOOP
                EXECUTE format('TRUNCATE TABLE cortex.%I CASCADE', r.tablename);
            END LOOP;
        END $$;
    """)
    cur.execute("TRUNCATE auth.users CASCADE;")
    conn.close()
    yield

@pytest_asyncio.fixture(scope="function")
async def db_pool(empty_db):
    pool = await create_test_pool(DB_URL)
    yield pool
    await pool.close()
