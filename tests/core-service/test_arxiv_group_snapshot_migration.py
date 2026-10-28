"""Verifikasi schema dan batas role pada migrasi cache global arXiv."""
import os
import psycopg2


def test_global_snapshot_schema_and_service_permissions(run_migrations):
    """Cache baru kosong dan role API hanya mempunyai hak baca metadata publik."""
    with psycopg2.connect(os.environ['DATABASE_URL']) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT relrowsecurity FROM pg_class WHERE oid='cortex.arxiv_group_snapshots'::regclass")
            assert cursor.fetchone()[0] is True
            cursor.execute("SELECT count(*) FROM cortex.arxiv_group_snapshots")
            assert cursor.fetchone()[0] == 0
            cursor.execute("SELECT has_table_privilege('cortex_api','cortex.arxiv_group_snapshots','SELECT'), has_table_privilege('cortex_api','cortex.arxiv_group_snapshots','INSERT'), has_table_privilege('cortex_worker','cortex.arxiv_group_snapshots','INSERT')")
            assert cursor.fetchone() == (True, False, True)
