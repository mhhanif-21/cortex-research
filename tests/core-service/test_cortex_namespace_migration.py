"""Menguji migrasi namespace pada database baru, legacy, dan namespace bersama nyata."""

import os
import json
import subprocess
from contextlib import contextmanager
from uuid import uuid4
from urllib.parse import urlsplit, urlunsplit

import psycopg2
import asyncpg
import pytest
from psycopg2 import sql

from persistence.cortex_namespace import ENUMS, FUNCTIONS, HEAD, TABLES
from scripts.tools.database_audit_reader import collect

DATABASE_URL = os.environ["DATABASE_URL"]


@contextmanager
def isolated_database():
    """Membuat database sementara terpisah agar pengujian upgrade tidak mengubah fixture lain."""
    name = "namespace_" + uuid4().hex
    admin = psycopg2.connect(DATABASE_URL)
    try:
        admin.autocommit = True
        admin.cursor().execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(name)))
    finally:
        admin.close()
    url = urlunsplit(urlsplit(DATABASE_URL)._replace(path="/" + name))
    try:
        yield url
    finally:
        admin = psycopg2.connect(DATABASE_URL)
        try:
            admin.autocommit = True
            admin.cursor().execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
        finally:
            admin.close()


def migrate(url, command="upgrade", target="head", success=True):
    """Menjalankan Alembic pada database sementara dan memeriksa hasil tanpa mencetak koneksi."""
    environment = dict(os.environ, DATABASE_URL=url)
    result = subprocess.run(
        ["alembic", command, target], cwd="/workspace/core-service", env=environment,
        capture_output=True, text=True,
    )
    assert (result.returncode == 0) is success, result.stderr


def test_fresh_install_keeps_unrelated_public_objects():
    """Instalasi baru tidak mengambil tabel atau histori public milik aplikasi lain."""
    with isolated_database() as url:
        with psycopg2.connect(url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("CREATE TABLE public.papers (id text PRIMARY KEY)")
                cursor.execute("INSERT INTO public.papers VALUES ('recall-paper')")
                cursor.execute("CREATE TABLE public.alembic_version (version_num varchar(32))")
                cursor.execute("INSERT INTO public.alembic_version VALUES ('recall-head')")
        migrate(url)
        with psycopg2.connect(url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT id FROM public.papers")
                assert cursor.fetchall() == [("recall-paper",)]
                cursor.execute("SELECT version_num FROM public.alembic_version")
                assert cursor.fetchone()[0] == "recall-head"
                cursor.execute("SELECT version_num FROM cortex.alembic_version")
                assert cursor.fetchone()[0] == HEAD
                cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname='cortex'")
                assert set(TABLES) <= {row[0] for row in cursor.fetchall()}


def legacy_layout(connection):
    """Memindahkan objek Cortex yang tersedia ke public untuk mensimulasikan instalasi b7."""
    with connection.cursor() as cursor:
        for name in TABLES:
            cursor.execute("SELECT to_regclass(%s)", (f"cortex.{name}",))
            if cursor.fetchone()[0] is not None:
                cursor.execute(sql.SQL("ALTER TABLE cortex.{} SET SCHEMA public").format(sql.Identifier(name)))
        for name in ENUMS:
            cursor.execute("SELECT to_regtype(%s)", (f"cortex.{name}",))
            if cursor.fetchone()[0] is not None:
                cursor.execute(sql.SQL("ALTER TYPE cortex.{} SET SCHEMA public").format(sql.Identifier(name)))
        for signature in FUNCTIONS:
            cursor.execute("SELECT to_regprocedure(%s)", (f"cortex.{signature}",))
            if cursor.fetchone()[0] is not None:
                cursor.execute(f"ALTER FUNCTION cortex.{signature} SET SCHEMA public")
                cursor.execute(f"ALTER FUNCTION public.{signature} SET search_path TO public,pg_catalog,cortex")
        cursor.execute("ALTER TABLE cortex.alembic_version SET SCHEMA public")
        cursor.execute("SET search_path TO public,pg_catalog,cortex")


def snapshot(cursor, schema):
    """Membaca seluruh kolom legacy agar perubahan kolom b8 tidak mengaburkan preservasi data."""
    columns = {
        "papers": (
            "id", "tenant_id", "user_id", "arxiv_id", "source_revision", "title",
            "authors", "abstract_en", "abstract_id", "translation_status", "published_at",
            "status", "abstract_hash", "created_at", "updated_at", "version",
        ),
        "reports": (
            "id", "tenant_id", "user_id", "paper_id", "job_id", "content_markdown",
            "content_hash", "status", "generated_at", "deleted_at", "created_at",
            "updated_at", "version",
        ),
        "memberships": (
            "id", "tenant_id", "user_id", "role", "status", "invited_by", "joined_at",
            "revoked_at", "created_at", "updated_at", "version",
        ),
        "daily_lists": (
            "id", "tenant_id", "user_id", "local_date", "status", "created_at",
            "updated_at", "version",
        ),
        "daily_list_items": (
            "id", "tenant_id", "user_id", "daily_list_id", "paper_id", "topic_slot_id",
            "rank", "offered_at", "triage_state", "created_at", "updated_at", "version",
        ),
    }
    result = {}
    for name, legacy_columns in columns.items():
        selected_columns = sql.SQL(", ").join(map(sql.Identifier, legacy_columns))
        cursor.execute(sql.SQL(
            "SELECT row_to_json(t)::text FROM (SELECT {} FROM {}.{} ORDER BY id) t"
        ).format(selected_columns, sql.Identifier(schema), sql.Identifier(name)))
        result[name] = cursor.fetchall()
    return result


def test_legacy_b7_upgrade_preserves_records_counts_relations_and_triggers():
    """Upgrade legacy b7 mempertahankan data, FK Auth, RLS, dan fungsi trigger."""
    with isolated_database() as url:
        migrate(url, target="b7arxivcount01")
        with psycopg2.connect(url) as connection:
            legacy_layout(connection)
            with connection.cursor() as cursor:
                cursor.execute("INSERT INTO auth.users(id) VALUES (gen_random_uuid()) RETURNING id")
                user_id = cursor.fetchone()[0]
                tenant_id, paper_id, list_id = map(str, (uuid4(), uuid4(), uuid4()))
                cursor.execute("INSERT INTO memberships(id,tenant_id,user_id,role,status) VALUES (gen_random_uuid(),%s,%s,'owner','active')", (tenant_id, user_id))
                cursor.execute("INSERT INTO papers(id,tenant_id,user_id,arxiv_id,source_revision,title,status) VALUES (%s,%s,%s,'2601.00001','v1','Preserved','discovered')", (paper_id, tenant_id, user_id))
                cursor.execute("INSERT INTO reports(id,tenant_id,user_id,paper_id,status) VALUES (gen_random_uuid(),%s,%s,%s,'report_ready')", (tenant_id, user_id, paper_id))
                cursor.execute("INSERT INTO daily_lists(id,tenant_id,user_id,local_date) VALUES (%s,%s,%s,'2026-10-14')", (list_id, tenant_id, user_id))
                cursor.execute("INSERT INTO daily_list_items(id,tenant_id,user_id,daily_list_id,paper_id,rank) VALUES (gen_random_uuid(),%s,%s,%s,%s,1)", (tenant_id, user_id, list_id, paper_id))
                cursor.execute("INSERT INTO arxiv_daily_counts(tenant_id,user_id,local_date,count,updated_at,timezone,category_codes,refresh_hour) VALUES (%s,%s,'2026-10-14',17,now(),'America/New_York',ARRAY['cs.AI'],now())", (tenant_id, user_id))
                before = snapshot(cursor, "public")
        migrate(url)
        with psycopg2.connect(url) as connection:
            with connection.cursor() as cursor:
                assert snapshot(cursor, "cortex") == before
                cursor.execute("SELECT to_regclass('public.papers'),to_regclass('public.alembic_version')")
                assert cursor.fetchone() == (None, None)
                cursor.execute("SELECT count(*) FROM cortex.papers p JOIN auth.users u ON u.id=p.user_id")
                assert cursor.fetchone()[0] == 1
                cursor.execute("SELECT count, category_counts, data_status FROM cortex.arxiv_daily_counts WHERE tenant_id=%s AND user_id=%s", (tenant_id, user_id))
                assert cursor.fetchone() == (17, {}, "unavailable")
                cursor.execute("""
                    SELECT paper.decision, paper.decision_actor, paper.decided_at,
                           paper.report_generated_at = COALESCE(
                               report.generated_at, report.created_at, report.updated_at
                           )
                    FROM cortex.papers paper
                    JOIN cortex.reports report ON report.paper_id=paper.id
                    WHERE paper.id=%s
                """, (paper_id,))
                assert cursor.fetchone() == ("undecided", "unknown", None, True)
                cursor.execute("""
                    SELECT available_at=created_at,
                           expires_at=available_at + interval '24 hours',
                           finalized_at, finalized_by
                    FROM cortex.daily_lists WHERE id=%s
                """, (list_id,))
                assert cursor.fetchone() == (True, True, None, None)
                cursor.execute("""
                    SELECT decision, decision_actor, decided_at
                    FROM cortex.daily_list_items WHERE daily_list_id=%s
                """, (list_id,))
                assert cursor.fetchone() == ("undecided", "unknown", None)
                cursor.execute("SELECT bool_and(rowsecurity) FROM pg_tables WHERE schemaname='cortex' AND tablename<>'alembic_version'")
                assert cursor.fetchone()[0]
                cursor.execute("SELECT proconfig FROM pg_proc WHERE oid='cortex.is_tenant_owner(uuid)'::regprocedure")
                assert "search_path=cortex, pg_catalog, public, extensions" in cursor.fetchone()[0]
                cursor.execute("SELECT to_regprocedure('cortex.set_daily_list_publication_window()'),to_regprocedure('cortex.preserve_successful_report_timestamp()')")
                assert all(cursor.fetchone())
                cursor.execute("SET LOCAL search_path TO public")
                cursor.execute("UPDATE cortex.reports SET generated_at=now() WHERE paper_id=%s", (paper_id,))
        migrate(url, "downgrade", "b8fase2runtime01")
        migrate(url)
        with psycopg2.connect(url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT title FROM cortex.papers WHERE id=%s", (paper_id,))
                assert cursor.fetchone()[0] == "Preserved"


def test_known_legacy_revision_without_markers_is_rejected():
    """Histori revision Cortex tanpa tabel penanda tidak diadopsi sebagai schema aplikasi."""
    with isolated_database() as url:
        with psycopg2.connect(url) as connection:
            connection.cursor().execute(
                "CREATE TABLE public.alembic_version (version_num varchar(32));"
                "INSERT INTO public.alembic_version VALUES ('b7arxivcount01')"
            )
        migrate(url, success=False)


def test_downgrade_collision_leaves_namespace_intact():
    """Benturan public membatalkan downgrade beserta seluruh perubahan parsialnya."""
    with isolated_database() as url:
        migrate(url)
        with psycopg2.connect(url) as connection:
            connection.cursor().execute("CREATE TABLE public.papers (id text)")
        migrate(url, "downgrade", "b8fase2runtime01", success=False)
        with psycopg2.connect(url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT version_num FROM cortex.alembic_version")
                assert cursor.fetchone()[0] == HEAD
                cursor.execute("SELECT count(*) FROM pg_policies WHERE schemaname='cortex' AND policyname='cortex_service_access'")
                assert cursor.fetchone()[0] == len(TABLES)


@pytest.mark.asyncio
async def test_read_only_audit_collects_real_namespace_grants_and_hashes():
    """Pembaca audit mengumpulkan head, RLS, grants, dan hash tanpa mengubah database nyata."""
    connection = await asyncpg.connect(DATABASE_URL)
    try:
        report = await collect(connection, "cortex")
        assert report["migration_heads"]["cortex"] == [HEAD]
        assert set(report["counts"]) == set(TABLES)
        assert set(report["identity_hashes"]) == set(TABLES)
        assert all(len(value) == 32 for value in report["identity_hashes"].values())
        assert report["foreign_table_access"] == []
        assert any(row["contype"] == "f" and row["referenced_schema"] == "auth" for row in report["constraints"])
        assert {row["rolname"] for row in report["service_roles"]} == {"cortex_api", "cortex_worker", "cortex_keda"}
        json.dumps(report)
    finally:
        await connection.close()
