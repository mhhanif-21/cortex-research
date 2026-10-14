"""Pembaca metadata PostgreSQL dalam transaksi read-only tanpa keluaran connection string."""

import asyncio
import json
import sys

import asyncpg
from persistence.cortex_namespace import TABLES


def quote_identifier(value: str) -> str:
    """Mengutip identifier SQL yang dibaca dari katalog atau konfigurasi."""
    return '"' + value.replace('"', '""') + '"'


async def collect(connection, schema: str) -> dict:
    """Membaca versi, struktur, grants, RLS, dan jumlah yang terlihat oleh role auditor."""
    report = {"count_scope": "database_role_visibility", "schema": schema}
    async with connection.transaction(readonly=True, isolation="repeatable_read"):
        report["role"] = dict(await connection.fetchrow("SELECT current_user AS current_role, session_user AS session_role"))
        report["schemas"] = [row["schema_name"] for row in await connection.fetch("SELECT schema_name FROM information_schema.schemata ORDER BY schema_name")]
        report["tables"] = [dict(row) for row in await connection.fetch("SELECT tablename, tableowner, rowsecurity FROM pg_tables WHERE schemaname=$1 ORDER BY tablename", schema)]
        report["policies"] = [dict(row) for row in await connection.fetch("SELECT tablename, policyname, roles, cmd FROM pg_policies WHERE schemaname=$1 ORDER BY tablename, policyname", schema)]
        report["grants"] = [dict(row) for row in await connection.fetch("SELECT grantee, table_name, privilege_type FROM information_schema.table_privileges WHERE table_schema=$1 ORDER BY grantee, table_name, privilege_type", schema)]
        report["role_flags"] = [dict(row) for row in await connection.fetch("SELECT rolname, rolsuper, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname=current_user")]
        report["migration_heads"] = {}
        for candidate in dict.fromkeys((schema, "public")):
            table = f"{quote_identifier(candidate)}.alembic_version"
            if await connection.fetchval("SELECT to_regclass($1)", table):
                report["migration_heads"][candidate] = [row["version_num"] for row in await connection.fetch(f"SELECT version_num FROM {table}")]
        present = {row["tablename"] for row in report["tables"]}
        report["counts"] = {}
        report["identity_hashes"] = {}
        for name in TABLES:
            if name in present:
                table = f"{quote_identifier(schema)}.{quote_identifier(name)}"
                report["counts"][name] = await connection.fetchval(f"SELECT count(*) FROM {table}")
                report["identity_hashes"][name] = await connection.fetchval(
                    f"SELECT md5(COALESCE(string_agg(md5(to_jsonb(t)::text), '' "
                    f"ORDER BY md5(to_jsonb(t)::text)), '')) FROM {table} t"
                )
        report["constraints"] = [dict(row) for row in await connection.fetch(
            "SELECT t.relname AS table_name,c.conname,c.contype::text AS contype,c.convalidated,"
            "r.relname AS referenced_table,n.nspname AS referenced_schema "
            "FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid "
            "JOIN pg_namespace s ON s.oid=t.relnamespace "
            "LEFT JOIN pg_class r ON r.oid=c.confrelid "
            "LEFT JOIN pg_namespace n ON n.oid=r.relnamespace "
            "WHERE s.nspname=$1 ORDER BY t.relname,c.conname", schema,
        )]
        report["service_roles"] = [dict(row) for row in await connection.fetch(
            "SELECT rolname,rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole,"
            "rolinherit,rolreplication FROM pg_roles "
            "WHERE rolname IN ('cortex_api','cortex_worker','cortex_keda') ORDER BY rolname"
        )]
        report["foreign_table_access"] = [dict(row) for row in await connection.fetch(
            "SELECT role.rolname,n.nspname AS schema_name,t.relname AS table_name "
            "FROM pg_roles role CROSS JOIN pg_class t JOIN pg_namespace n ON n.oid=t.relnamespace "
            "WHERE role.rolname IN ('cortex_api','cortex_worker','cortex_keda') "
            "AND t.relkind IN ('r','p','v','m','f') AND n.nspname<>'cortex' "
            "AND n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema' "
            "AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid='pg_class'::regclass "
            "AND d.objid=t.oid AND d.deptype='e') "
            "AND has_schema_privilege(role.oid,n.oid,'USAGE') "
            "AND has_table_privilege(role.oid,t.oid,'SELECT,INSERT,UPDATE,DELETE') "
            "ORDER BY role.rolname,n.nspname,t.relname"
        )]
        report["buckets"] = []
        if await connection.fetchval("SELECT to_regclass('storage.buckets')"):
            report["buckets"] = [dict(row) for row in await connection.fetch("SELECT id, public FROM storage.buckets ORDER BY id")]
    return report


async def main() -> int:
    """Menerima kredensial melalui stdin dan mengembalikan hanya metadata allowlist."""
    connection = None
    try:
        request = json.load(sys.stdin)
        connection = await asyncpg.connect(request["database_url"], timeout=20, command_timeout=30)
        report = await collect(connection, request["schema"])
        print(json.dumps(report))
        return 0
    except Exception:
        print("Audit database gagal; periksa koneksi dan izin baca metadata tanpa membagikan kredensial.", file=sys.stderr)
        return 1
    finally:
        if connection is not None:
            await connection.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
