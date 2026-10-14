"""Pemformat log JSON worker dengan allowlist field dan redaksi rahasia."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

_URL_PATTERN = re.compile(
    r"(?i)\b(?:https?|postgres(?:ql)?|mysql|redis|amqps?|mongodb(?:\+srv)?|private)://[^\s'\"<>]+"
)
_SECRET_PATTERN = re.compile(
    r"(?i)([\"']?(?:password|passwd|pwd|token|api[_-]?key|secret|authorization|"
    r"access[_-]?token|refresh[_-]?token|service[_-]?role[_-]?key)[\"']?\s*[:=]\s*[\"']?)"
    r"[^,\s\"'&}]+"
)
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_PAYLOAD_PATTERN = re.compile(
    r"(?i)([\"']?payload[\"']?\s*[:=]\s*)"
    r"(?:\{.*|\[.*|\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*'|[^,\s]+)"
)
_STRING_FIELDS = (
    "job_id",
    "job_type",
    "correlation_id",
    "outcome",
    "failure_code",
    "error_category",
)
_INTEGER_FIELDS = ("attempt_count", "processed_count")


def _redact_text(value: str) -> str:
    """Menyamarkan URI, kredensial, token, dan nilai payload dalam teks log."""

    redacted = _URL_PATTERN.sub("[REDACTED_URL]", value)
    redacted = _BEARER_PATTERN.sub("Bearer [REDACTED]", redacted)
    redacted = _SECRET_PATTERN.sub(r"\1[REDACTED]", redacted)
    return _PAYLOAD_PATTERN.sub(r"\1[REDACTED]", redacted)


class StructuredJsonFormatter(logging.Formatter):
    """Menyusun satu record worker menjadi JSON dengan field yang diizinkan."""

    def format(self, record: logging.LogRecord) -> str:
        """Membentuk JSON ringkas dan menyaring seluruh extra di luar allowlist."""

        payload: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": _redact_text(record.name),
            "message": _redact_text(record.getMessage()),
        }
        for field_name in _STRING_FIELDS:
            value = getattr(record, field_name, None)
            if value is not None:
                payload[field_name] = _redact_text(str(value))
        for field_name in _INTEGER_FIELDS:
            value = getattr(record, field_name, None)
            if isinstance(value, int) and not isinstance(value, bool):
                payload[field_name] = value
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


class StructuredJsonHandler(logging.StreamHandler):
    """Handler stream worker yang memakai formatter JSON tersensor."""

    def __init__(self) -> None:
        """Menyiapkan handler stream dengan formatter JSON worker."""

        super().__init__()
        self.setFormatter(StructuredJsonFormatter())
