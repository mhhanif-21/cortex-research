"""Run the Docker-bound local readiness gate for Sprint 5A terminal E2E.

The command checks only runtime reachability and configuration shape. It never
prints secret values, provider payloads, or chain-of-thought. The script is
intentionally executed from the Worker image through ``make s5a-readiness`` so
the Docker-first construction boundary cannot be bypassed accidentally.

Traceability: S5A-T01, IC-JOB-001, OPS-RUN-001, TS-BE-001/002, TS-DATA-003.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


PLACEHOLDER_PREFIXES = ("replace-with-", "your-", "changeme")
LIVE_FLAGS = {
    "PROVIDER_MODE": "live",
    "LIVE_PROVIDER_SMOKE_ENABLED": "true",
    "LLM_GENERATION_ENABLED": "true",
    "AZURE_TRANSLATOR_ENABLED": "true",
    "RANKING_PROVIDER_ENABLED": "false",
    "TRANSLATION_FALLBACK_ENABLED": "false",
    "PROVIDER_QUOTA_FAIL_CLOSED": "true",
}
REQUIRED_LIVE_ENV = (
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "AZURE_TRANSLATOR_API_KEY",
    "AZURE_TRANSLATOR_ENDPOINT",
    "AZURE_TRANSLATOR_REGION",
)
BOUNDED_INTEGER_RULES = {
    "AZURE_TRANSLATOR_MAX_CHARACTERS_PER_RUN": (1, 20000),
    "AZURE_TRANSLATOR_MAX_REQUESTS_PER_RUN": (1, 10),
    "AZURE_TRANSLATOR_TIMEOUT_SECONDS": (1, 15),
    "AZURE_TRANSLATOR_MAX_RETRIES": (0, 1),
    "AZURE_TRANSLATOR_COST_LIMIT_MINOR_PER_RUN": (1, None),
    "PROVIDER_COST_LIMIT_MINOR_PER_RUN": (1, None),
    "PROVIDER_COST_LIMIT_MINOR_PER_DAY": (1, None),
    "LLM_MAX_CALLS_PER_RUN": (1, 30),
    "REPORT_MAX_ATTEMPTS_PER_DAY": (1, 3),
    "REPORT_ATTEMPT_TIMEOUT_MINUTES": (30, 30),
    "MAX_REPAIR_CYCLES": (0, 3),
}
QUEUE_COLUMNS = {
    "job_id",
    "user_id",
    "job_type",
    "business_key",
    "payload_ref",
    "status",
    "priority",
    "attempt_count",
    "next_attempt_at",
    "lease_owner",
    "lease_expires_at",
    "heartbeat_at",
    "correlation_id",
    "error_reason",
    "created_at",
    "updated_at",
}


@dataclass(frozen=True)
class ReadinessCheck:
    """One redacted readiness result shown to the owner.

    ``status`` is one of ``PASS``, ``BLOCKED``, or ``FAIL``. ``detail`` must
    contain only safe categories and variable names, never credential values
    or provider response bodies.
    """

    name: str
    status: str
    detail: str


def _is_placeholder(value: str | None) -> bool:
    """Return whether a configuration value is absent or an example value."""
    normalized = (value or "").strip().lower()
    return not normalized or normalized.startswith(PLACEHOLDER_PREFIXES)


def _check(name: str, status: str, detail: str) -> ReadinessCheck:
    """Build a result while keeping output limited to safe text."""
    return ReadinessCheck(name=name, status=status, detail=detail)


def _parse_int(env: Mapping[str, str], key: str) -> int | None:
    """Parse a bounded setting without exposing its raw value in errors."""
    try:
        return int(env.get(key, ""))
    except (TypeError, ValueError):
        return None


def check_environment(env: Mapping[str, str] | None = None) -> list[ReadinessCheck]:
    """Validate Docker boundary, live-provider flags, and bounded guardrails.

    Parameters:
        env: Environment mapping, injectable for deterministic tests.

    Returns:
        Redacted configuration checks. No network or provider call is made.
    """
    values = env or os.environ
    checks: list[ReadinessCheck] = []

    if values.get("S5A_EXECUTION_BOUNDARY", "").strip().lower() == "docker":
        checks.append(_check("docker_execution_boundary", "PASS", "container execution marker is present"))
    else:
        checks.append(_check("docker_execution_boundary", "BLOCKED", "run through Docker via make s5a-readiness"))

    database_url = values.get("DATABASE_URL")
    if _is_placeholder(database_url):
        checks.append(_check("database_configuration", "BLOCKED", "DATABASE_URL is missing or a placeholder"))
    else:
        checks.append(_check("database_configuration", "PASS", "DATABASE_URL is configured"))

    for key, expected in LIVE_FLAGS.items():
        actual = values.get(key, "").strip().lower()
        if actual == expected:
            checks.append(_check(f"config_{key.lower()}", "PASS", f"{key} matches the S5A live gate"))
        else:
            checks.append(_check(f"config_{key.lower()}", "BLOCKED", f"{key} must be {expected!r}"))

    for key in REQUIRED_LIVE_ENV:
        if _is_placeholder(values.get(key)):
            checks.append(_check(f"credential_{key.lower()}", "BLOCKED", f"{key} is missing or a placeholder"))
        else:
            checks.append(_check(f"credential_{key.lower()}", "PASS", f"{key} is configured"))

    language_checks = {
        "AZURE_TRANSLATOR_SOURCE_LANGUAGE": "en",
        "AZURE_TRANSLATOR_TARGET_LANGUAGE": "id",
    }
    for key, expected in language_checks.items():
        if values.get(key, "").strip().lower() == expected:
            checks.append(_check(f"config_{key.lower()}", "PASS", f"{key} is {expected}"))
        else:
            checks.append(_check(f"config_{key.lower()}", "BLOCKED", f"{key} must be {expected}"))

    for key, (minimum, maximum) in BOUNDED_INTEGER_RULES.items():
        parsed = _parse_int(values, key)
        if parsed is None:
            checks.append(_check(f"bound_{key.lower()}", "BLOCKED", f"{key} must be an integer"))
            continue
        if parsed < minimum or (maximum is not None and parsed > maximum):
            checks.append(_check(f"bound_{key.lower()}", "BLOCKED", f"{key} is outside the approved bound"))
        else:
            checks.append(_check(f"bound_{key.lower()}", "PASS", f"{key} is within the approved bound"))

    return checks


def check_script_prerequisites() -> ReadinessCheck:
    """Verify that the existing bounded provider smoke is available locally."""
    smoke_script = Path(__file__).with_name("s5_e05_live_smoke.py")
    if smoke_script.is_file():
        return _check("script_prerequisites", "PASS", "S5 provider smoke harness is available")
    return _check("script_prerequisites", "BLOCKED", "S5 provider smoke harness is missing")


def check_core_service(url: str | None = None) -> ReadinessCheck:
    """Check Core health without printing response content or headers."""
    health_url = (url or os.getenv("CORE_HEALTH_URL", "http://core-service:8000/health")).strip()
    if _is_placeholder(health_url):
        return _check("core_service", "BLOCKED", "CORE_HEALTH_URL is missing or a placeholder")
    try:
        request = Request(health_url, method="GET")
        with urlopen(request, timeout=3) as response:
            if response.status == 200:
                return _check("core_service", "PASS", "health endpoint returned HTTP 200")
            return _check("core_service", "BLOCKED", f"health endpoint returned HTTP {response.status}")
    except HTTPError as exc:
        return _check("core_service", "BLOCKED", f"health endpoint returned HTTP {exc.code}")
    except (TimeoutError, URLError, OSError, ValueError):
        return _check("core_service", "BLOCKED", "health endpoint is unreachable")


async def check_database(database_url: str | None = None) -> ReadinessCheck:
    """Check PostgreSQL reachability and the IC-JOB queue schema.

    The asyncpg import is deferred so configuration-only unit tests do not
    require database tooling on the host or in the generic test image.
    """
    connection_url = (database_url or os.getenv("DATABASE_URL", "")).strip()
    if _is_placeholder(connection_url):
        return _check("database_queue", "BLOCKED", "DATABASE_URL is missing or a placeholder")
    try:
        import asyncpg
    except ImportError:
        return _check("database_queue", "BLOCKED", "asyncpg is unavailable in the execution image")

    connection = None
    try:
        connection = await asyncpg.connect(connection_url, timeout=3)
        result = await connection.fetchval("SELECT 1")
        if result != 1:
            return _check("database_queue", "FAIL", "database probe returned an invalid result")
        table = await connection.fetchval("SELECT to_regclass('public.job_queue')")
        if table != "job_queue":
            return _check("database_queue", "BLOCKED", "public.job_queue is missing")
        rows = await connection.fetch(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'job_queue'
            """
        )
        columns = {str(row["column_name"]) for row in rows}
        if not QUEUE_COLUMNS <= columns:
            return _check("database_queue", "BLOCKED", "job_queue schema is incomplete")
        return _check("database_queue", "PASS", "database and IC-JOB queue schema are reachable")
    except Exception:
        return _check("database_queue", "BLOCKED", "database or queue probe failed")
    finally:
        if connection is not None:
            await connection.close()


def render_report(checks: list[ReadinessCheck]) -> int:
    """Print redacted owner-facing output and return the deterministic exit code."""
    failed = sum(check.status == "FAIL" for check in checks)
    blocked = sum(check.status == "BLOCKED" for check in checks)
    overall = "FAIL" if failed else "BLOCKED" if blocked else "PASS"
    print(f"S5A-READINESS status={overall}")
    for check in checks:
        print(f"[{check.status}] {check.name}: {check.detail}")
    print(f"S5A-READINESS summary pass={len(checks) - failed - blocked} blocked={blocked} fail={failed}")
    return 1 if failed else 2 if blocked else 0


def run_readiness() -> int:
    """Run all local checks in a stable order without contacting providers."""
    checks = check_environment()
    checks.append(check_script_prerequisites())
    checks.append(check_core_service())
    checks.append(asyncio.run(check_database()))
    return render_report(checks)


def main(argv: list[str] | None = None) -> int:
    """Dispatch the supported terminal E2E readiness command."""
    parser = argparse.ArgumentParser(description="Sprint 5A Docker-bound terminal E2E helper")
    parser.add_argument("command", choices=("readiness",))
    args = parser.parse_args(argv)
    if args.command == "readiness":
        return run_readiness()
    return 1


if __name__ == "__main__":
    sys.exit(main())
