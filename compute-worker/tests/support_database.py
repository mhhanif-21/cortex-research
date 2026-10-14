"""Utilitas koneksi PostgreSQL untuk pengujian integrasi worker."""

from __future__ import annotations

import asyncpg


async def create_test_pool(
    database_url: str,
    *,
    role: str | None = None,
) -> asyncpg.Pool:
    """Membuat pool test dengan skema aplikasi sebagai jalur pencarian utama."""

    server_settings = {
        "search_path": "cortex,pg_catalog,public,extensions",
    }
    if role is not None:
        server_settings["role"] = role
    return await asyncpg.create_pool(database_url, server_settings=server_settings)
