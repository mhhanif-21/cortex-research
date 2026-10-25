"""Drill dump/restore yang dibatasi pada database PostgreSQL Docker sementara."""

from __future__ import annotations

import os
import re
import subprocess
from contextlib import closing
from pathlib import Path

from psycopg2.extensions import parse_dsn


class DatabaseRecoveryError(RuntimeError):
    """Kegagalan drill yang tidak mengungkapkan URL atau kredensial database."""


def temporary_connection(url: str, *, restore: bool = False) -> dict[str, str]:
    """Menolak endpoint production, host override dan nama database restore yang tidak terisolasi."""
    try:
        connection = parse_dsn(url)
    except Exception as exc:
        raise DatabaseRecoveryError("Koneksi database sementara tidak valid.") from exc
    allowed = {"host", "port", "dbname", "user", "password"}
    database = connection.get("dbname", "")
    if set(connection) - allowed or not re.fullmatch(r"cortex-test-db-[A-Za-z0-9_-]+", connection.get("host", "")) or connection.get("port", "5432") != "5432" or connection.get("user") != "postgres":
        raise DatabaseRecoveryError("Drill hanya menerima server Docker database test sementara.")
    if restore:
        valid_name = re.fullmatch(r"cortex_restore_[a-f0-9]{32}", database)
    else:
        valid_name = database == "cortex"
    if not valid_name:
        raise DatabaseRecoveryError("Nama database tidak diizinkan untuk drill dump/restore.")
    return connection


def _execute(command: list[str], connection: dict[str, str], runner) -> None:
    """Meneruskan kredensial melalui environment dan menolak kegagalan utilitas PostgreSQL."""
    environment = os.environ.copy()
    environment.update({"PGHOST": connection["host"], "PGPORT": connection.get("port", "5432"),
                        "PGUSER": connection["user"], "PGPASSWORD": connection.get("password", ""),
                        "PGDATABASE": connection["dbname"]})
    # Bersihkan override koneksi yang tidak berasal dari pasangan database test tervalidasi.
    for name in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS"):
        environment.pop(name, None)
    try:
        result = runner(command, env=environment, capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DatabaseRecoveryError("Utilitas dump/restore tidak tersedia atau melewati batas waktu.") from exc
    if result.returncode:
        raise DatabaseRecoveryError("Perintah dump/restore gagal; target tidak dinyatakan pulih.")


def backup_and_restore(source_url: str, target_url: str, archive: Path, runner=subprocess.run) -> None:
    """Menguji dump custom dan restore tanpa clean hanya ke database sementara yang masih kosong."""
    import psycopg2

    source = temporary_connection(source_url)
    target = temporary_connection(target_url, restore=True)
    if source["host"] != target["host"] or source["dbname"] == target["dbname"]:
        raise DatabaseRecoveryError("Target restore harus database terpisah pada server test yang sama.")
    if archive.exists():
        raise DatabaseRecoveryError("Arsip sudah tersedia; drill tidak menimpa backup sebelumnya.")
    try:
        with closing(psycopg2.connect(**target)) as connection, connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')")
            if cursor.fetchone()[0]:
                raise DatabaseRecoveryError("Target restore wajib kosong; penghapusan data otomatis dilarang.")
    except psycopg2.Error as exc:
        raise DatabaseRecoveryError("Database restore sementara tidak dapat diperiksa.") from exc
    _execute(["pg_dump", "--format=custom", "--no-owner", "--no-privileges", "--file", str(archive)], source, runner)
    _execute(["pg_restore", "--exit-on-error", "--no-owner", "--no-privileges", "--dbname", target["dbname"], str(archive)], target, runner)
