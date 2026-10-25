"""Drill PostgreSQL nyata dan pengamanan target dump/restore lokal."""

import os
import subprocess
from types import SimpleNamespace
from contextlib import closing
from uuid import uuid4

import asyncpg
import psycopg2
from psycopg2 import sql
from psycopg2.extensions import make_dsn
import pytest

from core_service.infrastructure.configuration_runtime import AsyncpgConfigurationRepository
from scripts.tools.database_backup_restore import DatabaseRecoveryError, backup_and_restore, temporary_connection, _execute
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS


@pytest.mark.asyncio
async def test_dump_restore_preserves_schema_head_and_production_records(tmp_path):
    """Memulihkan schema, versi dan goal/kategori yang ditulis repository produksi ke DB baru."""
    source_url = os.environ["DATABASE_URL"]
    source = temporary_connection(source_url)
    target = {**source, "dbname": "cortex_restore_" + uuid4().hex}
    target_url = make_dsn(**target)
    tenant, user = uuid4(), uuid4()
    pool = await asyncpg.create_pool(source_url, server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        repository = AsyncpgConfigurationRepository(pool)
        goal = await repository.replace_goal(str(tenant), str(user), "Recovery drill research goal")
        category = await repository.create_category(str(tenant), str(user), "Recovery drill category", None)
        expected_head = await pool.fetchval("SELECT version_num FROM cortex.alembic_version")
    finally:
        await pool.close()
    admin = psycopg2.connect(**source)
    admin.autocommit = True
    try:
        with admin.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target["dbname"])))
        archive = tmp_path / "recovery.dump"
        backup_and_restore(source_url, target_url, archive)
        assert archive.stat().st_size > 0
        with closing(psycopg2.connect(**target)) as restored, restored.cursor() as cursor:
            cursor.execute("SELECT version_num FROM cortex.alembic_version")
            assert cursor.fetchone()[0] == expected_head
            cursor.execute("SELECT id,goal_text,version FROM cortex.research_goals WHERE tenant_id=%s AND user_id=%s", (str(tenant), str(user)))
            assert cursor.fetchone() == (goal, "Recovery drill research goal", 1)
            cursor.execute("SELECT id,name FROM cortex.categories WHERE tenant_id=%s AND user_id=%s", (str(tenant), str(user)))
            assert cursor.fetchone() == (category["id"], "Recovery drill category")
        with pytest.raises(DatabaseRecoveryError, match="kosong"):
            backup_and_restore(source_url, target_url, tmp_path / "second.dump")
    finally:
        with admin.cursor() as cursor:
            cursor.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(target["dbname"])))
        admin.close()


@pytest.mark.parametrize("url", [
    "postgresql://postgres:fixture@db.example.invalid/cortex",
    "postgresql://postgres:fixture@cortex-test-db-unit/cortex?hostaddr=192.0.2.1",
    "postgresql://postgres:fixture@cortex-test-db-unit.example.invalid/cortex",
    "postgresql://postgres:fixture@cortex-test-db-unit/production",
])
def test_recovery_refuses_non_ephemeral_endpoint(url):
    """Menolak production, DNS eksternal dan override host sebelum menjalankan perintah."""
    with pytest.raises(DatabaseRecoveryError):
        temporary_connection(url)


def test_restore_refuses_source_database_name():
    """Mencegah restore menimpa database sumber bahkan ketika host test sah."""
    with pytest.raises(DatabaseRecoveryError):
        temporary_connection("postgresql://postgres:fixture@cortex-test-db-unit/cortex", restore=True)


@pytest.mark.parametrize("failure", ["exit", "timeout"])
def test_dump_restore_command_failure_is_safe(failure):
    """Melaporkan kegagalan command tanpa membocorkan password ke argv atau exception."""
    connection = temporary_connection("postgresql://postgres:fixture-password@cortex-test-db-unit/cortex")

    def runner(command, **kwargs):
        """Memeriksa pengiriman password dan menirukan kegagalan utilitas eksternal."""
        assert "fixture-password" not in " ".join(command)
        assert kwargs["env"]["PGPASSWORD"] == "fixture-password"
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 1)
        return SimpleNamespace(returncode=1, stderr="fixture-password")

    with pytest.raises(DatabaseRecoveryError) as error:
        _execute(["pg_dump"], connection, runner)
    assert "fixture-password" not in str(error.value)
