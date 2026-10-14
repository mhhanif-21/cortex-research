"""Pembuatan pool database worker dengan namespace aplikasi yang terisolasi."""

from __future__ import annotations

import asyncpg


async def create_worker_pool(database_url: str) -> asyncpg.Pool:
    """Membuat pool asyncpg yang mengutamakan skema aplikasi Cortex."""

    return await asyncpg.create_pool(
        database_url,
        min_size=1,
        max_size=2,
        server_settings={
            "role": "cortex_worker",
            "search_path": "cortex,pg_catalog,public,extensions",
        },
    )
