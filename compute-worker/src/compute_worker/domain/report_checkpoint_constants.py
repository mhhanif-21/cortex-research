"""Konstanta versi schema dan prefix penyimpanan checkpoint report."""

from __future__ import annotations

# Versi schema checkpoint ini. Wajib disertakan di setiap checkpoint agar
# Worker bisa validasi kompatibilitas sebelum me-resume (AID-002 §8).
CHECKPOINT_SCHEMA_VERSION = "1.0"

# Prefix yang dipakai pada payload_ref untuk membedakan backend storage.
# "memory://" dipakai oleh InMemoryCheckpointStore (untuk test dan dev).
# "gs://" atau "s3://" akan digunakan saat real object storage tersedia.
MEMORY_STORE_PREFIX = "memory://"
