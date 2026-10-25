"""Penyensoran metadata bersarang pada boundary audit dan kesalahan publik."""

from typing import Any


SENSITIVE_KEYS = frozenset({
    "token", "password", "api_key", "prompt", "secret", "personal_payload",
    "authorization", "cookie",
})
REDACTED = "***REDACTED***"


def redact_sensitive_fields(value: Any) -> Any:
    """Menyalin metadata sambil menyensor kunci sensitif pada objek dan daftar bersarang."""
    if isinstance(value, dict):
        return {
            key: REDACTED if any(part in str(key).lower() for part in SENSITIVE_KEYS)
            else redact_sensitive_fields(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_sensitive_fields(item) for item in value]
    return value
