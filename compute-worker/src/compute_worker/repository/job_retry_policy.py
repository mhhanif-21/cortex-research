"""Kebijakan retry harian dan batas attempt untuk job queue worker."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

DEFAULT_RETRY_DELAY_HOURS = 4
DEFAULT_MAX_ATTEMPTS_PER_DAY = 3
DEFAULT_ATTEMPT_TIMEOUT_MINUTES = 35
BUSINESS_TIMEZONE = ZoneInfo("Asia/Jakarta")

# Module constants preserved for backwards compatibility
RETRY_DELAY_HOURS = DEFAULT_RETRY_DELAY_HOURS
MAX_ATTEMPTS_PER_DAY = DEFAULT_MAX_ATTEMPTS_PER_DAY


def get_retry_delay_hours() -> float:
    """Membaca jeda retry job dalam jam dari environment dengan nilai default."""
    raw = os.getenv("REPORT_RETRY_DELAY_HOURS")
    if raw is not None and raw.strip():
        try:
            val = float(raw.strip())
            if val > 0:
                return val
        except ValueError:
            pass
    return float(DEFAULT_RETRY_DELAY_HOURS)


def get_max_attempts_per_day() -> int:
    """Membaca jumlah maksimum percobaan job per hari dari environment."""
    raw = os.getenv("REPORT_MAX_ATTEMPTS_PER_DAY")
    if raw is not None and raw.strip():
        try:
            val = int(raw.strip())
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_MAX_ATTEMPTS_PER_DAY


def get_attempt_timeout_minutes() -> int:
    """Membaca batas waktu percobaan job dari environment dengan nilai default."""
    raw = os.getenv("REPORT_ATTEMPT_TIMEOUT_MINUTES")
    if raw is not None and raw.strip():
        try:
            val = int(raw.strip())
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_ATTEMPT_TIMEOUT_MINUTES


def _utc_business_day_bounds(now: datetime) -> tuple[datetime, datetime]:
    """Return the UTC bounds of the product's current Asia/Jakarta day.

    Queue timestamps remain UTC in PostgreSQL.  The retry policy is a business
    rule, so the daily window must be calculated in the product timezone rather
    than from the worker host's local timezone.
    """

    if now.tzinfo is None:
        raise ValueError("retry-policy timestamps must be timezone-aware")
    utc_now = now.astimezone(timezone.utc)
    local_now = utc_now.astimezone(BUSINESS_TIMEZONE)
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    local_end = local_start + timedelta(days=1)
    return (
        local_start.astimezone(timezone.utc),
        local_end.astimezone(timezone.utc),
    )
