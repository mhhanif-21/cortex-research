"""Operasi manifest aset privat bersama untuk seluruh writer laporan."""


async def uncommitted_assets(pool, assets: tuple) -> tuple:
    """Melindungi aset committed sebelum kompensasi upload yang gagal."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT object_key FROM report_private_assets WHERE object_key=ANY($1::text[])",
                                [asset.object_key for asset in assets])
    committed = {row["object_key"] for row in rows}
    return tuple(asset for asset in assets if asset.object_key not in committed)


async def insert_report_assets(conn, assets: tuple, report_id, now) -> None:
    """Menyimpan manifest dalam transaksi yang sama dengan laporan siap baca."""
    for asset in assets:
        await conn.execute(
            """INSERT INTO report_private_assets
               (id,report_id,tenant_id,user_id,visual_id,object_key,source_hash,content_hash,content_type,content_length,created_at)
               VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) ON CONFLICT(report_id,visual_id) DO NOTHING""",
            asset.asset_id, report_id, asset.tenant_id, asset.user_id, asset.visual_id, asset.object_key,
            asset.source_hash, asset.content_hash, asset.content_type, len(asset.payload), now,
        )
