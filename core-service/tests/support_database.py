"""Pengaturan koneksi PostgreSQL untuk tes integrasi Core Service."""

TEST_DATABASE_SERVER_SETTINGS = {
    "search_path": "cortex,pg_catalog,public,extensions",
}
"""Memastikan query tes yang tidak berkualifikasi memakai tabel Cortex."""
