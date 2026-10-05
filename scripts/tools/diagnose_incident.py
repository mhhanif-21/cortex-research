"""Menarik dan meringkas log runtime Cortex Research untuk diagnosis insiden.

Perintah menyusun query Log Analytics untuk core dan worker, menyensor nilai
rahasia, dan menulis bundle diagnostik tanpa pernah mencetak secret. Skrip
dijalankan di host karena membutuhkan sesi az login milik owner.

Traceability: OPS-OBS-001, OPS-RUN-001.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence

import diagnose_incident_azure as azure


DEFAULT_SINCE = "24h"
DEFAULT_LIMIT = 300
CORE_APP_NAME = "cortex-core"
WORKER_JOB_NAME = "cortex-worker"
RESOURCE_GROUP = os.getenv("CORTEX_RESOURCE_GROUP", "cortex-research-prod-rg")
WORKSPACE_NAME = os.getenv("CORTEX_LOG_ANALYTICS_WORKSPACE")
CORE_APP = os.getenv("CORTEX_CORE_APP", "cortex-core")
WORKER_JOB = os.getenv("CORTEX_WORKER_JOB", "cortex-worker")
MIGRATE_JOB = os.getenv("CORTEX_MIGRATE_JOB", "cortex-migrate")
SEVERITY_REGEX = r"(?i)(error|critical|warning|traceback|exception|failed|degraded)"
WINDOW_PATTERN = re.compile(r"^(?P<value>\d+)(?P<unit>[smhd])$")

REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(postgres(?:ql)?://[^:@/\s]+:)[^@/\s]+(@)", re.IGNORECASE), r"\1***\2"),
    (re.compile(r"(?i)(password|passwd|pwd)\s*[=:]\s*[^\s,;\"']+"), r"\1=***"),
    (re.compile(r"(?i)(authorization\s*:\s*bearer)\s+\S+"), r"\1 ***"),
    (re.compile(r"(?i)(api[_-]?key|secret|token|shared[_-]?key)\s*[=:]\s*[^\s,;\"']+"), r"\1=***"),
    (re.compile(r"(?i)(x-api-key\s*:\s*)\S+"), r"\1***"),
    (re.compile(r"(?i)(x-goog-api-key['\"]?\s*:\s*)\S+"), r"\1***"),
    (re.compile(r"(?i)([?&](?:key|api[_-]?key|access[_-]?token|token|password|secret)=)[^&\s\"']+"), r"\1***"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "***JWT***"),
)

SIGNATURE_NOISE: tuple[re.Pattern[str], ...] = (
    re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?"),
    re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
    re.compile(r"\b[0-9a-fA-F]{16,}\b"),
    re.compile(r"\b\d+(?:\.\d+)?\b"),
)


@dataclass(frozen=True)
class DiagnosticOptions:
    """Opsi filter yang dipakai untuk menyusun query diagnostik."""

    since: timedelta
    source: str
    contains: str | None
    severity_only: bool
    limit: int


def parse_window(value: str) -> timedelta:
    """Mengubah rentang waktu ringkas seperti 24h atau 30m menjadi timedelta."""
    match = WINDOW_PATTERN.match(value.strip())
    if not match:
        raise ValueError(
            f"Rentang waktu tidak valid: {value!r}. Gunakan format seperti 30m, 24h, atau 7d."
        )
    amount = int(match.group("value"))
    if amount <= 0:
        raise ValueError("Rentang waktu harus lebih besar dari nol.")
    factors = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return timedelta(seconds=amount * factors[match.group("unit")])


def window_start(since: timedelta, now: datetime | None = None) -> datetime:
    """Menghitung titik awal jendela waktu dalam UTC."""
    reference = now or datetime.now(timezone.utc)
    return reference - since


def redact_text(text: str) -> str:
    """Menyensor nilai rahasia yang mungkin muncul pada baris log."""
    redacted = text
    for pattern, replacement in REDACTION_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def normalize_signature(line: str) -> str:
    """Meringkas baris log menjadi tanda tangan stabil untuk pengelompokan."""
    signature = line
    for pattern in SIGNATURE_NOISE:
        signature = pattern.sub("<n>", signature)
    return re.sub(r"\s+", " ", signature).strip()[:200]


def signature_counts(lines: Sequence[str]) -> list[tuple[str, int]]:
    """Menghitung frekuensi tanda tangan error untuk peringkat awal analisis."""
    counts: dict[str, int] = {}
    for line in lines:
        key = normalize_signature(line)
        counts[key] = counts.get(key, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def build_log_query(options: DiagnosticOptions, since_iso: str) -> str:
    """Menyusun query KQL Log Analytics untuk sumber dan filter terpilih."""
    clauses = ["ContainerAppConsoleLogs_CL", f"| where TimeGenerated > datetime({since_iso})"]
    if options.source == "core":
        clauses.append(f'| where ContainerAppName_s == "{CORE_APP_NAME}"')
    elif options.source == "worker":
        clauses.append(f'| where ContainerJobName_s == "{WORKER_JOB_NAME}"')
    else:
        clauses.append(
            f'| where ContainerAppName_s == "{CORE_APP_NAME}"'
            f' or ContainerJobName_s == "{WORKER_JOB_NAME}"'
        )
    if options.contains:
        clauses.append(f'| where Log_s has "{options.contains}"')
    if options.severity_only:
        clauses.append(f'| where Log_s matches regex @"{SEVERITY_REGEX}"')
    clauses.append(
        "| project TimeGenerated, Log_s, ContainerAppName_s, ContainerJobName_s,"
        " ContainerGroupName_s, RevisionName_s"
    )
    clauses.append(f"| top {options.limit} by TimeGenerated desc")
    return "\n".join(clauses)


@dataclass
class DiagnosticResult:
    """Hasil koleksi diagnostik yang siap diringkas dan ditulis ke bundle."""

    workspace: str
    resource_group: str
    context: azure.RuntimeContext
    log_rows: list[dict[str, Any]]
    notes: list[str]


def build_queries(options: DiagnosticOptions, since_iso: str) -> list[tuple[str, str]]:
    """Menyusun daftar query berlabel untuk satu sesi diagnosis."""
    queries: list[tuple[str, str]] = []
    if options.contains:
        queries.append(
            ("identifier", build_log_query(replace(options, severity_only=False), since_iso))
        )
    if options.severity_only:
        queries.append(("severity", build_log_query(options, since_iso)))
    else:
        queries.append(
            ("all-lines", build_log_query(replace(options, severity_only=False), since_iso))
        )
    return queries


def collect(options: DiagnosticOptions, since_iso: str) -> DiagnosticResult:
    """Mengumpulkan konteks runtime dan baris log dari Azure Log Analytics."""
    workspace = azure.discover_workspace(RESOURCE_GROUP, WORKSPACE_NAME)
    context = azure.collect_runtime_context(RESOURCE_GROUP, CORE_APP, WORKER_JOB, MIGRATE_JOB)
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    notes: list[str] = []
    for label, query in build_queries(options, since_iso):
        try:
            query_rows = azure.query_logs(workspace, query)
        except azure.AzureCommandError as error:
            notes.append(f"query {label} gagal: {redact_text(str(error))}")
            continue
        for row in query_rows:
            key = (str(row.get("TimeGenerated")), str(row.get("Log_s")))
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    rows.sort(key=lambda row: str(row.get("TimeGenerated")))
    return DiagnosticResult(
        workspace=workspace,
        resource_group=RESOURCE_GROUP,
        context=context,
        log_rows=rows,
        notes=notes,
    )


def print_summary(result: DiagnosticResult) -> None:
    """Mencetak ringkasan diagnostik yang sudah disensor ke stdout."""
    print(f"[diagnose] workspace={result.workspace} rg={result.resource_group}")
    print(f"[diagnose] core={result.context.core_image}")
    print(f"[diagnose] worker={result.context.worker_image}")
    failed = [
        row
        for row in result.context.job_executions
        if str(row.get("status")) not in ("Succeeded", "Running", "Processing", "Pending")
    ]
    for row in result.context.job_executions[-5:]:
        print(f"[diagnose] eksekusi {row.get('name')} status={row.get('status')} mulai={row.get('start')}")
    if failed:
        print(f"[diagnose] eksekusi gagal terdeteksi: {len(failed)}")
    core_count = sum(1 for row in result.log_rows if row.get("ContainerAppName_s") == CORE_APP_NAME)
    worker_count = sum(1 for row in result.log_rows if row.get("ContainerJobName_s") == WORKER_JOB_NAME)
    print(f"[diagnose] baris log: core={core_count} worker={worker_count} total={len(result.log_rows)}")
    lines = [str(row.get("Log_s") or "") for row in result.log_rows]
    for signature, count in signature_counts(lines)[:5]:
        print(f"[diagnose] tanda tangan [{count}x] {redact_text(signature)}")
    for note in result.notes:
        print(f"[diagnose] catatan: {note}")
    for row in result.log_rows[-10:]:
        log_line = redact_text(str(row.get("Log_s") or ""))[:200]
        print(f"[diagnose] baris {row.get('TimeGenerated')} | {log_line}")


def render_bundle(result: DiagnosticResult, options: DiagnosticOptions) -> str:
    """Menyusun bundle diagnostik teks yang sudah disensor dari hasil koleksi."""
    lines: list[str] = [
        f"workspace: {result.workspace}",
        f"resource_group: {result.resource_group}",
        f"source: {options.source}",
        f"since: {options.since}",
        f"contains: {options.contains or '-'}",
        f"severity_only: {options.severity_only}",
        "",
        "## runtime",
        f"core_image: {result.context.core_image}",
        f"worker_image: {result.context.worker_image}",
        f"migrate_image: {result.context.migrate_image}",
        "",
        "## job_executions",
    ]
    for row in result.context.job_executions:
        lines.append(f"{row.get('start')} {row.get('name')} {row.get('status')} end={row.get('end')}")
    log_lines = [str(row.get("Log_s") or "") for row in result.log_rows]
    lines.append("")
    lines.append("## signatures")
    for signature, count in signature_counts(log_lines):
        lines.append(f"[{count}x] {redact_text(signature)}")
    lines.append("")
    lines.append("## log_rows")
    for row in result.log_rows:
        source = row.get("ContainerAppName_s") or row.get("ContainerJobName_s") or "-"
        log_line = redact_text(str(row.get("Log_s") or ""))
        lines.append(f"{row.get('TimeGenerated')} [{source}] {log_line}")
    if result.notes:
        lines.extend(["", "## notes", *result.notes])
    return "\n".join(lines) + "\n"


def write_bundle(
    result: DiagnosticResult,
    options: DiagnosticOptions,
    output_dir: str = "diagnostics",
    now: datetime | None = None,
) -> Path:
    """Menulis bundle diagnostik ke berkas di direktori keluaran."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    reference = now or datetime.now(timezone.utc)
    path = directory / f"diagnose-{reference.strftime('%Y%m%dT%H%M%SZ')}.log"
    path.write_text(render_bundle(result, options), encoding="utf-8")
    return path


def build_argument_parser() -> argparse.ArgumentParser:
    """Membangun parser argumen untuk perintah diagnostik."""
    parser = argparse.ArgumentParser(
        description="Menarik dan meringkas log diagnostik Cortex Research."
    )
    parser.add_argument("--since", default=DEFAULT_SINCE, help="Jendela waktu ke belakang (30m, 24h, 7d).")
    parser.add_argument(
        "--source", choices=("all", "core", "worker"), default="all", help="Sumber log yang ditarik."
    )
    parser.add_argument("--id", dest="identifier", default=None, help="correlation_id, job_id, atau report_run_id.")
    parser.add_argument("--search", default=None, help="Teks bebas yang dicari pada baris log.")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Jumlah maksimum baris per query.")
    parser.add_argument("--all-lines", action="store_true", help="Sertakan semua baris, bukan hanya error/warning.")
    parser.add_argument("--dry-run", action="store_true", help="Cetak query tanpa memanggil Azure.")
    return parser


def options_from_args(args: argparse.Namespace) -> DiagnosticOptions:
    """Mengubah argumen CLI menjadi opsi diagnostik yang tervalidasi."""
    return DiagnosticOptions(
        since=parse_window(args.since),
        source=args.source,
        contains=args.identifier or args.search,
        severity_only=not args.all_lines,
        limit=args.limit,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Titik masuk CLI diagnostik: pratinjau query atau koleksi nyata dari Azure."""
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    try:
        options = options_from_args(args)
    except ValueError as error:
        parser.error(str(error))
    start = window_start(options.since)
    since_iso = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    if args.dry_run:
        print(
            f"# Sumber: {options.source} | sejak: {start.isoformat()} | "
            f"id: {options.contains or '-'} | severity_only: {options.severity_only}"
        )
        for label, query in build_queries(options, since_iso):
            print(f"# {label}")
            print(query)
        return 0
    try:
        result = collect(options, since_iso)
    except azure.AzureCommandError as error:
        print(f"[diagnose] gagal mengambil data: {redact_text(str(error))}", file=sys.stderr)
        return 1
    bundle_path = write_bundle(result, options)
    print(f"[diagnose] bundle={bundle_path}")
    print_summary(result)
    return 0 if result.log_rows else 2


if __name__ == "__main__":
    sys.exit(main())
