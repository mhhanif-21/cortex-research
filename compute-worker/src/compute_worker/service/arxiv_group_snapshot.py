"""Memakai ulang satu snapshot global lintas akun tanpa memegang lock konfigurasi pengguna."""
import json
from datetime import timezone
from contracts.arxiv_catalog import ARXIV_TAXONOMY
from compute_worker.domain.arxiv import ArxivMalformedDataError


async def refresh_group_snapshot(pool, adapter, clock) -> None:
    """Menyerialkan refresh global per jam dan mempublikasikan hanya batch lengkap."""
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute("SELECT pg_advisory_xact_lock(hashtextextended('arxiv-global-groups',0))")
            now = clock().astimezone(timezone.utc)
            hour = now.replace(minute=0, second=0, microsecond=0)
            updated = await connection.fetchval("SELECT updated_at FROM arxiv_group_snapshots WHERE id=1")
            if updated is not None and updated >= hour:
                return
            batch = await adapter.count_group_announcements()
            if (set(batch.groups) != {group.key for group in ARXIV_TAXONOMY}
                or isinstance(batch.total_unique, bool) or not isinstance(batch.total_unique, int)
                or batch.total_unique < 0 or any(isinstance(value, bool) or not isinstance(value, int)
                    or value < 0 for value in batch.groups.values())):
                raise ArxivMalformedDataError("Arxiv global snapshot is incomplete")
            await connection.execute("""INSERT INTO arxiv_group_snapshots
                (id,announcement_date,total_unique,group_counts,updated_at) VALUES (1,$1,$2,$3::jsonb,$4)
                ON CONFLICT (id) DO UPDATE SET announcement_date=EXCLUDED.announcement_date,
                total_unique=EXCLUDED.total_unique,group_counts=EXCLUDED.group_counts,updated_at=EXCLUDED.updated_at""",
                batch.announcement_date, batch.total_unique, json.dumps(batch.groups), clock())
