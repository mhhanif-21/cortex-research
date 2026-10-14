"""Memigrasikan namespace Cortex pada database validation yang telah dipastikan terpisah."""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

ALEMBIC_CONFIG = Path("/app/alembic.ini")
LEGACY_MARKERS = ("papers", "memberships", "job_queue")
PROJECT_REF = re.compile(r"^[a-z0-9]{16,32}$")


class ValidationDatabaseError(RuntimeError):
    """Kegagalan database validation tanpa nilai koneksi atau secret."""


def _environment_database_url(path: Path) -> str:
    """Membaca DATABASE_URL dari file environment tanpa mencetak isinya."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValidationDatabaseError("Berkas environment database tidak tersedia.") from exc
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        if name.strip() != "DATABASE_URL":
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if value:
            return value
    raise ValidationDatabaseError("DATABASE_URL tidak tersedia pada berkas environment.")


def _database_identity(value: str) -> tuple[str, int, str, str, str | None]:
    """Menormalisasi endpoint dan ref proyek tanpa menyimpan kredensial."""
    parsed = urlsplit(value)
    if parsed.scheme not in {"postgres", "postgresql", "postgresql+psycopg2"}:
        raise ValidationDatabaseError("DATABASE_URL harus memakai PostgreSQL.")
    try:
        host = (parsed.hostname or "").casefold()
        port = parsed.port or 5432
    except ValueError as exc:
        raise ValidationDatabaseError("DATABASE_URL memiliki endpoint yang tidak valid.") from exc
    database = unquote(parsed.path.lstrip("/")).casefold()
    username = unquote(parsed.username or "").casefold()
    if not host or not database or not username:
        raise ValidationDatabaseError("DATABASE_URL harus memiliki host, database, dan username.")
    return host, port, database, username, _supabase_project_ref(host, username)


def _supabase_project_ref(host: str, username: str) -> str | None:
    """Mengambil project ref dari host project atau username pooler Supabase."""
    labels = host.split(".")
    if len(labels) >= 3 and labels[-2:] == ["supabase", "co"]:
        candidate = labels[-3]
        if candidate == "db" and len(labels) >= 4:
            candidate = labels[-4]
        if PROJECT_REF.fullmatch(candidate):
            return candidate
    if host.endswith(".pooler.supabase.com"):
        suffix = username.rsplit(".", 1)[-1]
        if suffix != username and PROJECT_REF.fullmatch(suffix):
            return suffix
    return None


def compare_environment_files(production_path: Path, validation_path: Path) -> None:
    """Menolak target validation yang menunjuk server dan database production."""
    production = _database_identity(_environment_database_url(production_path))
    validation = _database_identity(_environment_database_url(validation_path))
    production_ref, validation_ref = production[4], validation[4]
    same_database = (
        production_ref == validation_ref
        if production_ref and validation_ref
        else production[:3] == validation[:3]
    )
    if same_database:
        raise ValidationDatabaseError(
            "Target validation sama dengan database production; migrasi dibatalkan."
        )
    print("[validation-database] target=distinct")


def _connect() -> Any:
    """Membuka koneksi validation tanpa meneruskan URL ke argumen proses."""
    import psycopg2

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ValidationDatabaseError("DATABASE_URL tidak tersedia di container migrasi.")
    try:
        return psycopg2.connect(database_url, connect_timeout=15)
    except psycopg2.Error as exc:
        raise ValidationDatabaseError("Koneksi ke database validation gagal.") from exc


def _assert_fresh_namespace(connection: Any) -> None:
    """Mengizinkan instalasi baru atau histori public legacy yang dikenal saja."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='cortex')"
        )
        cortex_exists = cursor.fetchone()[0]
        if cortex_exists:
            cursor.execute(
                "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='cortex' AND c.relkind IN ('r','p','v','m','S','f')"
            )
            if cursor.fetchone()[0]:
                raise ValidationDatabaseError(
                    "Schema Cortex sudah berisi objek; migrasi validation dibatalkan."
                )
        cursor.execute(
            "SELECT to_regclass('public.alembic_version') IS NOT NULL"
        )
        has_legacy_history = cursor.fetchone()[0]
        if not has_legacy_history:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND c.relname = ANY(%s) "
                "AND c.relkind IN ('r','p'))",
                (list(LEGACY_MARKERS),),
            )
            if cursor.fetchone()[0]:
                raise ValidationDatabaseError(
                    "Objek legacy public ditemukan tanpa histori Alembic; migrasi dibatalkan."
                )
            return

        cursor.execute("SELECT version_num FROM public.alembic_version")
        legacy_heads = [row[0] for row in cursor.fetchall()]
        revisions = {
            revision.revision
            for revision in ScriptDirectory.from_config(Config(str(ALEMBIC_CONFIG))).walk_revisions()
        }
        if len(legacy_heads) != 1 or legacy_heads[0] not in revisions:
            raise ValidationDatabaseError(
                "Histori Alembic public bukan satu head legacy yang dikenal; migrasi dibatalkan."
            )
        cursor.execute(
            "SELECT count(*)=3 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='public' AND c.relname = ANY(%s) AND c.relkind IN ('r','p')",
            (list(LEGACY_MARKERS),),
        )
        if not cursor.fetchone()[0]:
            raise ValidationDatabaseError(
                "Histori Alembic public tidak memiliki tabel legacy Cortex yang diwajibkan."
            )
        cursor.execute("SELECT to_regclass('cortex.alembic_version') IS NOT NULL")
        if cursor.fetchone()[0]:
            raise ValidationDatabaseError(
                "Histori Cortex dan public sama-sama ada; migrasi validation dibatalkan."
            )


def migrate_validation_database() -> None:
    """Memvalidasi target kosong lalu menerapkan Alembic head secara atomik."""
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    connection = _connect()
    try:
        _assert_fresh_namespace(connection)
    finally:
        connection.close()

    config = Config(str(ALEMBIC_CONFIG))
    try:
        command.upgrade(config, "head")
    except Exception as exc:
        raise ValidationDatabaseError(
            "Migrasi validation gagal; periksa status schema sebelum mencoba ulang."
        ) from exc

    connection = _connect()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT version_num FROM cortex.alembic_version")
            applied = {row[0] for row in cursor.fetchall()}
        expected = set(ScriptDirectory.from_config(config).get_heads())
        if applied != expected:
            raise ValidationDatabaseError(
                "Head migrasi validation tidak cocok dengan Alembic head lokal."
            )
    finally:
        connection.close()
    print("[validation-database] migration=complete schema=cortex")


def verify_validation_database() -> None:
    """Memeriksa head, inventaris tabel, RLS, dan role Cortex secara read-only."""
    from persistence.cortex_namespace import HEAD, ROLES, TABLES

    connection = _connect()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT version_num FROM cortex.alembic_version")
            heads = {row[0] for row in cursor.fetchall()}
            cursor.execute(
                "SELECT tablename, rowsecurity FROM pg_tables WHERE schemaname='cortex'"
            )
            tables = {name: row_security for name, row_security in cursor.fetchall()}
            missing = set(TABLES) - set(tables)
            unprotected = {name for name in TABLES if not tables.get(name, False)}
            cursor.execute(
                "SELECT rolname, rolsuper, rolbypassrls, rolcanlogin, rolcreatedb, "
                "rolcreaterole, rolinherit, rolreplication FROM pg_roles "
                "WHERE rolname = ANY(%s)",
                ([*ROLES, "cortex_keda"],),
            )
            roles = {row[0]: row[1:] for row in cursor.fetchall()}
        if heads != {HEAD} or missing or unprotected:
            raise ValidationDatabaseError(
                "Schema Cortex, head migrasi, atau RLS tidak sesuai dengan kontrak lokal."
            )
        if set(roles) != {*ROLES, "cortex_keda"} or any(
            any(flags) for flags in roles.values()
        ):
            raise ValidationDatabaseError(
                "Role layanan Cortex belum lengkap atau memiliki hak berlebih."
            )
    finally:
        connection.close()
    print(
        f"[validation-database] verify=passed head={HEAD} "
        f"tables={len(TABLES)} rls={len(TABLES)} roles={len(roles)}"
    )


def main() -> int:
    """Menjalankan pembandingan target atau migrasi database validation."""
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    compare = subparsers.add_parser("compare")
    compare.add_argument("--production-env", type=Path, required=True)
    compare.add_argument("--validation-env", type=Path, required=True)
    subparsers.add_parser("migrate")
    subparsers.add_parser("verify")
    arguments = parser.parse_args()
    try:
        if arguments.command == "compare":
            compare_environment_files(arguments.production_env, arguments.validation_env)
        elif arguments.command == "migrate":
            migrate_validation_database()
        else:
            verify_validation_database()
        return 0
    except ValidationDatabaseError as exc:
        print(f"[validation-database] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
