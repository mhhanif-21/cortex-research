"""Endpoint liveness, readiness, dan versi layanan inti."""

from pathlib import Path
import os

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter()
_PROBE_TIMEOUT_SECONDS = 3.0


@router.get("/health", summary="Liveness check endpoint")
async def health_check() -> dict[str, str]:
    """Mengonfirmasi proses API masih hidup tanpa memeriksa dependensi."""
    return {"status": "ok"}


@router.get("/ready", summary="Readiness check endpoint")
async def readiness_check(request: Request) -> JSONResponse:
    """Memeriksa database, versi migrasi, antrean, dan Storage secara terbatas."""
    pool = request.app.state.core_runtime_bindings.get("database_pool")
    results: dict[str, str] = {"database": "unavailable", "schema": "unavailable", "queue": "unavailable"}
    if pool is not None:
        try:
            await pool.fetchval("SELECT 1")
            results["database"] = "ready"
            schema_probe = await pool.fetchrow(
                """SELECT current_schema() AS schema_name,
                          to_regclass('cortex.alembic_version') IS NOT NULL AS has_version_table,
                          to_regclass('cortex.job_queue') IS NOT NULL AS has_queue_table"""
            )
            expected_heads = _migration_heads()
            schema_ready = (
                schema_probe["schema_name"] == "cortex"
                and schema_probe["has_version_table"]
                and schema_probe["has_queue_table"]
            )
            if schema_ready:
                applied_heads = await pool.fetch("SELECT version_num FROM cortex.alembic_version")
                applied = {str(row["version_num"]) for row in applied_heads}
                results["schema"] = "ready" if applied == expected_heads else "mismatch"
                await pool.fetchval(
                    "SELECT COUNT(*) FROM cortex.job_queue WHERE status IN ('queued', 'retryable', 'running')"
                )
                results["queue"] = "ready"
            else:
                results["schema"] = "mismatch"
        except Exception:
            # Detail exception tidak dikirim ke client agar connection data tidak bocor.
            pass
    if request.app.state.core_runtime_mode == "production":
        results["storage"] = await _storage_probe()
    ready = all(value == "ready" for value in results.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready", "checks": results},
    )


@router.get("/version", summary="Version endpoint")
async def version() -> dict[str, str]:
    """Mengembalikan versi layanan Core."""
    return {"version": "1.0.0"}


def _migration_heads() -> set[str]:
    """Membaca head migrasi dari berkas Alembic yang ikut dalam image runtime."""
    config = Config(str(Path(__file__).parents[3] / "alembic.ini"))
    return set(ScriptDirectory.from_config(config).get_heads())


async def _storage_probe() -> str:
    """Memverifikasi bucket privat dengan request Admin Storage ber-timeout."""
    base_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    bucket = os.getenv("SUPABASE_REPORT_ASSET_BUCKET", "private-report-assets").strip()
    if not base_url.startswith("https://") or not service_key or not bucket:
        return "unavailable"
    try:
        async with httpx.AsyncClient(timeout=_PROBE_TIMEOUT_SECONDS) as client:
            response = await client.get(
                f"{base_url}/storage/v1/bucket/{bucket}",
                headers={"Authorization": f"Bearer {service_key}", "apikey": service_key},
            )
        return "ready" if response.status_code == 200 else "unavailable"
    except (httpx.HTTPError, ValueError):
        return "unavailable"
