"""Modul penjadwalan harian kanonik yang dipakai core-service dan compute-worker.

Perhitungan waktu berikutnya untuk inactivity, daily fetch, dan daily reminder
harus identik di kedua service sehingga hanya ada satu sumber kebenaran jadwal.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Asia/Jakarta"
DEFAULT_FETCH_TIME = time(6, 0)
DEFAULT_REMINDER_TIME = time(20, 0)
INACTIVITY_EXPIRY_HOURS = 24


def resolve_user_timezone(tz_name: str | None) -> ZoneInfo:
    """Mengembalikan zona waktu pengguna dengan fallback aman ke Asia/Jakarta."""

    if not tz_name or not tz_name.strip():
        return ZoneInfo(DEFAULT_TIMEZONE)
    try:
        return ZoneInfo(tz_name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def calculate_next_schedule_times(
    *,
    fetch_time: time,
    reminder_time: time,
    user_timezone: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, tuple[datetime, date]]:
    """Menghitung next_attempt_at UTC dan tanggal target lokal setiap job harian.

    Returns:
        Mapping job_type -> (utc_next_attempt_at, local_target_date).
    """

    tz = resolve_user_timezone(user_timezone)
    current_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    current_local = current_utc.astimezone(tz)
    today_local_date = current_local.date()

    # Inactivity mengambil alih daftar sebelumnya tepat saat masa pemilihan berakhir.
    fetch_dt_today = datetime.combine(today_local_date, fetch_time, tzinfo=tz)
    if fetch_dt_today <= current_local:
        fetch_target_date = today_local_date + timedelta(days=1)
        fetch_dt_target = datetime.combine(fetch_target_date, fetch_time, tzinfo=tz)
    else:
        fetch_target_date = today_local_date
        fetch_dt_target = fetch_dt_today
    inactivity_target_date = fetch_target_date
    inactivity_target_dt = fetch_dt_target

    # 2. daily_fetch: dijalankan tepat pada fetch_time.
    if fetch_dt_today <= current_local:
        fetch_target_date = today_local_date + timedelta(days=1)
        fetch_target_dt = datetime.combine(fetch_target_date, fetch_time, tzinfo=tz)
    else:
        fetch_target_date = today_local_date
        fetch_target_dt = fetch_dt_today

    # 3. daily_reminder: dijalankan tepat pada reminder_time.
    reminder_dt_today = datetime.combine(today_local_date, reminder_time, tzinfo=tz)
    if reminder_dt_today <= current_local:
        reminder_target_date = today_local_date + timedelta(days=1)
        reminder_target_dt = datetime.combine(reminder_target_date, reminder_time, tzinfo=tz)
    else:
        reminder_target_date = today_local_date
        reminder_target_dt = reminder_dt_today

    return {
        "inactivity_autonomous_generation": (
            inactivity_target_dt.astimezone(timezone.utc),
            inactivity_target_date,
        ),
        "daily_fetch": (
            fetch_target_dt.astimezone(timezone.utc),
            fetch_target_date,
        ),
        "daily_reminder": (
            reminder_target_dt.astimezone(timezone.utc),
            reminder_target_date,
        ),
    }


__all__ = [
    "DEFAULT_FETCH_TIME",
    "DEFAULT_REMINDER_TIME",
    "DEFAULT_TIMEZONE",
    "INACTIVITY_EXPIRY_HOURS",
    "calculate_next_schedule_times",
    "resolve_user_timezone",
]
