"""Fixture global untuk suite integrasi Core Service pada PostgreSQL ephemeral."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import psycopg2
import pytest

DB_URL = os.environ.get(
    "DATABASE_URL", "postgresql://postgres:postgres@cortex-test-db:5432/cortex"
)
CORE_SERVICE_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def run_migrations():
    """Terapkan migrasi Alembic sekali per sesi uji pada database terisolasi."""

    for _ in range(30):
        try:
            connection = psycopg2.connect(
                DB_URL, options="-c search_path=cortex,pg_catalog,public"
            )
            connection.close()
            break
        except Exception:
            time.sleep(1)
    else:
        pytest.fail("Database uji tidak siap")

    result = subprocess.run(
        ["alembic", "upgrade", "head"],
        cwd=str(CORE_SERVICE_DIR),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Migrasi gagal: {result.stderr}"


@pytest.fixture(autouse=True)
def isolated_arxiv_catalog(monkeypatch):
    """Menyekat I/O taxonomy eksternal; parser dan resolver produksi tetap dijalankan."""
    from core_service.infrastructure import category_catalog_runtime as catalog

    catalog.reset_arxiv_catalog_cache()
    monkeypatch.setattr(catalog, "_fetch_taxonomy_html", lambda _url: "")
    yield
    catalog.reset_arxiv_catalog_cache()
