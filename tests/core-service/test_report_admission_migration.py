"""Regresi migrasi additive ledger laporan pada instalasi yang sudah memiliki antrean."""

import os
import subprocess
from pathlib import Path
from uuid import uuid4

import psycopg2

from persistence.cortex_namespace import HEAD


def migrate(*arguments):
    """Menjalankan migrasi proyek terhadap database test yang sama secara berurutan."""
    result = subprocess.run(["alembic", *arguments], cwd=Path(__file__).parents[2] / "core-service", capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_upgrade_backfills_active_jobs_without_reinterpreting_provider_ledger(run_migrations):
    """Job aktif lama diakui meski melewati cap, dan riwayat panggilan provider tetap terpisah."""
    migrate("downgrade", "b9cortexnamespace01")
    tenant, user = uuid4(), uuid4()
    connection = psycopg2.connect(os.environ["DATABASE_URL"], options="-c search_path=cortex,pg_catalog,public")
    try:
        with connection:
            with connection.cursor() as cursor:
                for status in ("queued", "running", "retryable", "succeeded"):
                    cursor.execute(
                        "INSERT INTO job_queue(job_id,tenant_id,user_id,job_type,business_key,status) VALUES(%s,%s,%s,'report_generation_v2',%s,%s)",
                        (str(uuid4()), str(tenant), str(user), str(uuid4()), status),
                    )
                cursor.execute(
                    "INSERT INTO quota_usage_log(id,tenant_id,user_id,capability,provider,period_start,units) VALUES(%s,%s,%s,'report.write','gemini',CURRENT_DATE,99)",
                    (str(uuid4()), str(tenant), str(user)),
                )
        migrate("upgrade", "head")
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM report_admissions WHERE user_id=%s", (str(user),))
            assert cursor.fetchone()[0] == 3
            cursor.execute("SELECT sum(units) FROM quota_usage_log WHERE user_id=%s", (str(user),))
            assert cursor.fetchone()[0] == 99
            cursor.execute("SELECT version_num FROM cortex.alembic_version")
            assert cursor.fetchall() == [(HEAD,)]
    finally:
        connection.close()
        migrate("upgrade", "head")
