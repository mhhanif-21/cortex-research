"""Memastikan harness memakai namespace Cortex dan membersihkan tabel aplikasi."""

import os

import psycopg2

DB_URL = os.environ.get(
    "DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex"
)


def test_migration_trigger_and_namespace_cleanup(empty_db, cleanup_application_schema):
    """Migrasi otomatis tersedia dan cleanup mengosongkan tabel Cortex."""
    connection = psycopg2.connect(
        DB_URL, options="-c search_path=cortex,pg_catalog,public"
    )
    connection.autocommit = True
    cursor = connection.cursor()
    cursor.execute("SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.oid=to_regclass('cortex.alembic_version')")
    assert cursor.fetchone()[0] == "cortex"

    cursor.execute("INSERT INTO auth.users(id) VALUES (gen_random_uuid()) RETURNING id")
    user_id = cursor.fetchone()[0]
    cursor.execute(
        "INSERT INTO cortex.profiles(user_id, display_name) VALUES (%s, 'Harness probe')",
        (user_id,),
    )
    cursor.execute("SELECT count(*) FROM cortex.profiles")
    assert cursor.fetchone()[0] == 1

    cleanup_application_schema()
    cursor.execute("SELECT count(*) FROM cortex.profiles")
    assert cursor.fetchone()[0] == 0
    connection.close()
