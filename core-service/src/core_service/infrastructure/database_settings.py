"""Konfigurasi koneksi PostgreSQL khusus runtime Core Service."""

CORE_DATABASE_SERVER_SETTINGS = {
    "role": "cortex_api",
    "search_path": "cortex,pg_catalog,public,extensions",
}
"""Mengaktifkan peran API dan schema aplikasi sebelum katalog serta extension."""

CORE_PRIVILEGED_DATABASE_SERVER_SETTINGS = {
    "search_path": "cortex,pg_catalog,public,extensions",
}
"""Memilih schema Cortex tanpa mengganti peran operator bootstrap tepercaya."""
