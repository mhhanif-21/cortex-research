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
            conn = psycopg2.connect(
                DB_URL, options="-c search_path=cortex,pg_catalog,public"
            )
            conn.close()
            break
        except Exception:
            time.sleep(1)
    else:
        pytest.fail("DB not ready")
        
    result = subprocess.run(["alembic", "upgrade", "head"], cwd="/workspace/core-service", capture_output=True, text=True)
    assert result.returncode == 0, f"Upgrade failed: {result.stderr}"

@pytest.fixture(scope="function")
def cleanup_application_schema():
    """Membersihkan tabel aplikasi tanpa menyentuh tabel pada skema bersama."""
    def cleanup():
        """Mengosongkan tabel Cortex dan pengguna autentikasi uji."""
        conn = psycopg2.connect(
            DB_URL, options="-c search_path=cortex,pg_catalog,public"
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

    return cleanup


@pytest.fixture(scope="function")
def empty_db(cleanup_application_schema):
    """Menyediakan database bersih untuk pengujian terisolasi."""
    cleanup_application_schema()
    yield
