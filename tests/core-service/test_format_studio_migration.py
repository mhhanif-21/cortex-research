"""Verifikasi migrasi Studio, isolasi role dan rollback database terpisah."""

import os
import psycopg2
from test_cortex_namespace_migration import isolated_database, migrate


def test_studio_tables_have_rls_service_grants_and_no_client_grants(run_migrations):
    """Tabel Studio tidak menjadi akses langsung role browser pada database produksi."""
    with psycopg2.connect(os.environ["DATABASE_URL"]) as connection:
        with connection.cursor() as cursor:
            for table in ("format_studio_rooms", "format_studio_commands", "report_formats", "report_format_revisions"):
                cursor.execute("SELECT relrowsecurity FROM pg_class WHERE oid=%s::regclass", ("cortex." + table,))
                assert cursor.fetchone() == (True,)
                cursor.execute("SELECT has_table_privilege('cortex_api',%s,'SELECT,INSERT'), has_table_privilege('cortex_worker',%s,'SELECT,UPDATE')", ("cortex." + table,) * 2)
                assert cursor.fetchone() == (True, True)
                cursor.execute("SELECT count(*) FROM pg_policies WHERE schemaname='cortex' AND tablename=%s AND roles::text[] && ARRAY['public','authenticated','anon']", (table,))
                assert cursor.fetchone() == (0,)


def test_studio_upgrade_and_downgrade_round_trip_keeps_previous_head():
    """Upgrade dan rollback kosong mempertahankan objek dan histori aplikasi sebelumnya."""
    with isolated_database() as url:
        migrate(url)
        migrate(url, "downgrade", "c11arxivgroups01")
        with psycopg2.connect(url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT version_num FROM cortex.alembic_version")
                assert cursor.fetchone() == ("c11arxivgroups01",)
                cursor.execute("SELECT to_regclass('cortex.format_studio_rooms'),to_regclass('cortex.reports')")
                assert cursor.fetchone() == (None, "cortex.reports")
        migrate(url)
