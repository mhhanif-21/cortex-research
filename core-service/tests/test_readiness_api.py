"""Pengujian endpoint liveness, kesiapan dependensi, dan kebijakan CORS."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from core_service.api.health import _migration_heads
from core_service.app import create_app


class _Pool:
    """Pool uji yang meniru kontrak query asyncpg tanpa akses jaringan."""

    def __init__(
        self,
        revisions: set[str],
        *,
        fail_database: bool = False,
        schema_name: str = "cortex",
        has_version_table: bool = True,
        has_queue_table: bool = True,
    ) -> None:
        self.revisions = revisions
        self.fail_database = fail_database
        self.schema_name = schema_name
        self.has_version_table = has_version_table
        self.has_queue_table = has_queue_table

    async def fetchval(self, query: str) -> int:
        """Menjawab probe koneksi dan antrean sesuai skenario uji."""
        if self.fail_database:
            raise ConnectionError("database is unavailable")
        return 1 if query == "SELECT 1" else 0

    async def fetch(self, query: str) -> list[dict[str, str]]:
        """Mengembalikan versi migrasi yang diterapkan pada skenario uji."""
        if self.fail_database:
            raise ConnectionError("database is unavailable")
        return [{"version_num": revision} for revision in sorted(self.revisions)]

    async def fetchrow(self, query: str) -> dict[str, object]:
        """Mengembalikan introspeksi schema dan tabel Cortex untuk probe readiness."""
        if self.fail_database:
            raise ConnectionError("database is unavailable")
        return {
            "schema_name": self.schema_name,
            "has_version_table": self.has_version_table,
            "has_queue_table": self.has_queue_table,
        }


def _client(monkeypatch: pytest.MonkeyPatch) -> tuple[FastAPI, TestClient]:
    """Membuat klien aplikasi terisolasi dengan binding pool per instance."""
    monkeypatch.setenv("CORE_RUNTIME_MODE", "test")
    monkeypatch.delenv("CORE_CORS_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = create_app()
    return app, TestClient(app)


def test_health_is_liveness_only_while_readiness_checks_current_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    """Liveness tetap sehat dan readiness siap ketika migrasi image sudah diterapkan."""
    app, test_client = _client(monkeypatch)
    with test_client as client:
        app.state.core_runtime_bindings["database_pool"] = _Pool(_migration_heads())
        assert client.get("/health").json() == {"status": "ok"}
        response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ready", "schema": "ready", "queue": "ready"},
    }


def test_readiness_returns_503_for_unavailable_database_and_schema_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Koneksi database gagal dan head migrasi berbeda menahan rollout."""
    app, test_client = _client(monkeypatch)
    with test_client as client:
        app.state.core_runtime_bindings["database_pool"] = _Pool(set(), fail_database=True)
        unavailable = client.get("/ready")
    assert unavailable.status_code == 503
    assert unavailable.json()["checks"]["database"] == "unavailable"

    app, test_client = _client(monkeypatch)
    with test_client as client:
        app.state.core_runtime_bindings["database_pool"] = _Pool({"stale-revision"})
        mismatch = client.get("/ready")
    assert mismatch.status_code == 503
    assert mismatch.json()["checks"]["schema"] == "mismatch"

    app, test_client = _client(monkeypatch)
    with test_client as client:
        app.state.core_runtime_bindings["database_pool"] = _Pool(
            _migration_heads(), schema_name="public"
        )
        wrong_schema = client.get("/ready")
    assert wrong_schema.status_code == 503
    assert wrong_schema.json()["checks"]["schema"] == "mismatch"

    app, test_client = _client(monkeypatch)
    with test_client as client:
        app.state.core_runtime_bindings["database_pool"] = _Pool(
            _migration_heads(), has_version_table=False
        )
        missing_version_table = client.get("/ready")
    assert missing_version_table.status_code == 503
    assert missing_version_table.json()["checks"]["schema"] == "mismatch"


def test_cors_accepts_only_configured_origins_and_rejects_wildcard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Browser origin allowlist berlaku dan wildcard tidak dapat diaktifkan."""
    monkeypatch.setenv("CORE_RUNTIME_MODE", "test")
    monkeypatch.setenv("CORE_CORS_ALLOWED_ORIGINS", "https://client.example")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(create_app()) as client:
        allowed = client.get("/health", headers={"Origin": "https://client.example"})
        denied = client.get("/health", headers={"Origin": "https://other.example"})
    assert allowed.headers["access-control-allow-origin"] == "https://client.example"
    assert "access-control-allow-origin" not in denied.headers

    monkeypatch.setenv("CORE_CORS_ALLOWED_ORIGINS", "*")
    with pytest.raises(RuntimeError, match=r"valid HTTP\(S\) origins"):
        create_app()
